"""Local JSON routes. All analysis uses the same cohort filters and read-only data."""
from __future__ import annotations

import csv
import hashlib
import gzip
from dataclasses import asdict, astuple, dataclass, fields as dataclass_fields
import io
import re
from pathlib import Path
from typing import Iterable, Iterator
from weakref import finalize
from functools import lru_cache

from flask import Flask, Response, abort, request, url_for, g
from werkzeug.exceptions import BadRequest, HTTPException

from .data import Dataset, Filters, Module, Person, Sort, LookupKind, PERSON_MODULES, HOUSEHOLD_MODULES
from .modules.domains import DomainConflict, DomainNotFound, InvalidDomain
from .cohorts import EmploymentState, STATE_LABELS, baseline_description, cohort_history, trajectories, CohortHistory
from .protocol import (MetadataCatalog, PageData, OverviewData, PersonData, StoryData, HouseholdData,
                       CohortData, VariablesData, SavedCohortsData, TrajectoryValues, FamilyTableBuilder,
                       PredicateData, WireIndicatorCard, CohortSummary, FamilySnapshot, RESIDENCY_VIEWS, concept_detail, domain_indicators, field_values, indicator_metadata,
                       story_snapshots, variable_id)
from .layout import household_layout
from .api import COHORT, VERSUS, Versus, cohort_routes, flag_json, quality_routes, ref_json, scope, scope_errors, trajectories_blueprint, view_routes
from .composition import STORE_PATH, build_cohorts, build_concepts, build_distributions, build_domains, build_households, build_quality, build_rules, build_trajectories, build_views, check_concepts, connect
from .modules.cohorts import CohortConflict, CohortKind, Definition, InvalidCohortRequest, ResolvedCohort
from .modules.concepts import ConceptNotFound, Entity, Kind, Provenance
from .modules.distributions import Category, Comparison, Crosstab, CrosstabSide, Distribution
from .modules.rules import And, FilterSyntaxError, InRange, Issue, RulesFacade
from .modules.trajectories import Cohort, Observation, PersonNotFound, TimelineRow

PAGE_SIZE = 40
MEMBER_COLUMNS = [field.name for field in dataclass_fields(Person)]
METADATA_ENDPOINTS = ('metadata_manifest','metadata_versioned')

@dataclass(frozen=True)
class SavedSummary:
    """A snapshot cohort in the legacy session shape that the shell's cohort selector reads, until P4-8 deletes it with
    `/session` and the cookie. `baseline` holds only the wave, since a cohort's rule is no longer legacy filters, and
    `created` is the cohort's last update (a snapshot's members never change)."""
    identifier: str
    name: str
    baseline: Filters
    count: int
    created: str

class FilterError(BadRequest):
    """Filters that cannot be parsed or fail validation; the response lists each issue."""
    def __init__(self, issues: tuple[Issue, ...]) -> None:
        super().__init__(description='; '.join(issue.message for issue in issues))
        self.issues = issues

@dataclass(frozen=True)
class Selection:
    """The people a request's filters select: legacy parameters translated, then its `f=` filters, ANDed."""
    filters: Filters
    predicate: And | None
    texts: tuple[str, ...]
    warnings: tuple[Issue, ...]

    @property
    def data(self) -> PredicateData:
        return PredicateData(self.texts,self.warnings)

    @property
    def extra(self) -> tuple[str, ...]:
        """The `f=` filters that are not translated legacy parameters."""
        legacy=self.filters.predicate_filters()
        return tuple(text for text in self.texts if text not in legacy)

def unit_name(unit: Entity) -> str:
    return 'households' if unit is Entity.HOUSEHOLD else 'people'

def chart_heading(category: Category) -> dict[str, object]:
    return {'key':category.key,'label':category.label}

def distribution_json(chart: Distribution, rules: RulesFacade) -> dict[str, object]:
    """The `/distribution` payload for one concept: bars for a category, buckets for a number or money concept."""
    payload: dict[str, object] = {'concept':chart.concept.key,'kind':chart.concept.kind.value,'unit':unit_name(chart.unit),'total':chart.total,'missing':{reason.value:count for reason,count in chart.missing.items()}}
    if chart.concept.kind is Kind.CATEGORY:
        payload['bars']=[{**chart_heading(bar.category),'count':bar.count,'percent':bar.percent,
                          'filters':rules.format_filters(bar.drill)} for bar in chart.bars]
        return payload
    buckets=[]
    for bar in chart.bars:
        bounds=bar.category.condition
        assert isinstance(bounds,InRange)
        buckets.append({'label':bar.category.label,'minimum':bounds.minimum,'maximum':bounds.maximum,
                        'upper_inclusive':bounds.upper_inclusive,'count':bar.count,'percent':bar.percent,
                        'filters':rules.format_filters(bar.drill)})
    return {**payload,'buckets':buckets,'median':chart.median,'quartiles':list(chart.quartiles) if chart.quartiles else None}

def side_json(found: Comparison) -> dict[str, object]:
    """Side B of a compared `/distribution` chart (docs/design/phase4.md §5.3), on side A's bars."""
    side=found.b
    payload: dict[str, object] = {'total':side.total,'counts':list(side.counts),'percents':list(side.percents),
                                  'missing':{reason.value:count for reason,count in side.missing.items()}}
    if found.a.concept.kind is not Kind.CATEGORY:
        payload['median']=side.median
    return payload

def crosstab_side_json(side: CrosstabSide) -> dict[str, object]:
    return {'total':side.total,'cells':[[{'count':cell.count,'row_percent':cell.row_percent} for cell in line] for line in side.cells],
            'row_totals':list(side.row_totals),'column_totals':list(side.column_totals),'missing':side.missing}

def crosstab_json(chart: Crosstab, rules: RulesFacade) -> dict[str, object]:
    """The `/distribution` payload for a concept split by another; `missing` counts units missing either value."""
    return {'concept':chart.concept.key,'by':chart.by.key,'unit':unit_name(chart.unit),
            'rows':[chart_heading(row) for row in chart.rows],'columns':[chart_heading(column) for column in chart.columns],
            'cells':[[{'count':cell.count,'row_percent':cell.row_percent,'filters':rules.format_filters(cell.drill)}
                      for cell in line] for line in chart.cells],
            'row_totals':chart.row_totals,'column_totals':chart.column_totals,'total':chart.total,'missing':chart.missing}

def create_app(store_path: Path = STORE_PATH, warm: bool = False) -> Flask:
    """`warm` does the lazy per-process work now (about 3 s) so the first request after a restart is not the slow one."""
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 16_384
    # Retain DuckDB's database/catalog cache between requests. Each request still
    # opens its own connection, with its own temporary saved-cohort table.
    database = Dataset()
    finalize(app,database.close)
    survey = connect()
    finalize(app,survey.close)
    concepts = build_concepts(survey)
    check_concepts(concepts)
    rules = build_rules(survey,concepts)
    cohorts = build_cohorts(rules,store_path)  # migrates the user store once, at startup, before other stores open it
    distributions = build_distributions(survey,concepts)
    domains = build_domains(concepts,distributions,store_path)
    households = build_households(survey)
    app.register_blueprint(view_routes(build_views(concepts,store_path)))
    app.register_blueprint(cohort_routes(cohorts,rules))
    app.register_blueprint(scope_errors())
    trajectory_facade = build_trajectories(survey,concepts,distributions)  # not `trajectories`: the legacy function of that name is used below
    quality = build_quality(concepts)
    catalog=MetadataCatalog(database,concepts,domains,tuple(flag_json(flag) for flag in quality.flags()))
    catalog_json=app.json.dumps(catalog.data,separators=(',', ':'),sort_keys=True)
    metadata_version=hashlib.sha256(catalog_json.encode()).hexdigest()
    metadata_json='{"version":'+app.json.dumps(metadata_version)+','+catalog_json[1:]
    metadata_gzip=gzip.compress(metadata_json.encode(),mtime=0)

    def saved_summaries() -> tuple[SavedSummary, ...]:
        """The snapshot cohorts in the legacy session shape, most recently updated first. Dynamic cohorts are left out:
        the legacy selector calls every cohort a fixed set of people, and they are reached by `cohort=` instead."""
        return tuple(SavedSummary(summary.ref.id,summary.ref.name,Filters(wave=summary.wave),summary.count,summary.updated)
                     for summary in cohorts.list() if summary.ref.kind is CohortKind.SNAPSHOT)

    def legacy_cohort_id() -> str:
        """The snapshot that the legacy `cohort_id` parameter or `nids_cohort` cookie names (P4-8 deletes both)."""
        return request.args.get('cohort_id',request.cookies.get('nids_cohort',''))

    def legacy_cohort() -> ResolvedCohort | None:
        """A cookie naming no snapshot names no cohort, as before; an unknown `cohort_id` is a 404."""
        identifier=legacy_cohort_id()
        if identifier and any(saved.identifier==identifier for saved in saved_summaries()):
            return cohorts.resolve(identifier)
        if identifier and 'cohort_id' in request.args:
            abort(404,description='Saved cohort not found.')
        return None

    def active_cohort() -> ResolvedCohort | None:
        """The request's cohort: `cohort=<id>` through `scope` (404 or 409, never the entire dataset), else the legacy
        cookie or `cohort_id` while the frontend still sends them."""
        if 'active_cohort' not in g:
            g.active_cohort=scope(request,cohorts).a if COHORT in request.args else legacy_cohort()
        return g.active_cohort

    def members_of(active: ResolvedCohort | None) -> tuple[int, ...] | None:
        return tuple(sorted(active.members)) if active else None

    def versus() -> ResolvedCohort | None:
        """The comparison cohort, `vs=<id>`; read by comparable endpoints only, and never from the cookie."""
        return scope(request,cohorts,compare=True).b if request.args.get(VERSUS) else None

    def compare_json(other: ResolvedCohort, side: dict[str, object]) -> dict[str, object]:
        """The compare envelope (docs/design/phase4.md §5.2); `a` is None for the entire dataset."""
        active=active_cohort()
        return {'a':ref_json(active.ref) if active else None,'b':ref_json(other.ref),'b_side':side}

    @app.before_request
    def check_legacy_cohort() -> None:
        if request.endpoint not in METADATA_ENDPOINTS and 'cohort_id' in request.args and COHORT not in request.args:
            active_cohort()

    def dataset(chosen: Selection | None = None) -> Dataset:
        active=active_cohort()
        return Dataset(scope_ids=members_of(active),cohort_name=active.ref.name if active else None,
                       selected=matching(chosen) if chosen else None)

    def select(current: Filters, extra: Iterable[str]) -> Selection:
        """Translate `current` and AND it with `extra` filters; raises `FilterError` for syntax or validation errors."""
        texts=(*current.predicate_filters(),*extra)
        try:
            predicate=rules.parse_filters(texts)
        except FilterSyntaxError as error:
            concept,colon,_=error.text.partition(':')
            raise FilterError((Issue(concept if colon else None,str(error)),)) from error
        if predicate is None:
            return Selection(current,None,(),())
        report=rules.validate(predicate)
        if report.errors:
            raise FilterError(report.errors)
        return Selection(current,predicate,rules.format_filters(predicate),report.warnings)

    def requested(current: Filters) -> Selection:
        return select(current,request.args.getlist('f'))

    def matching(chosen: Selection) -> tuple[int, ...] | None:
        return rules.matching_people(chosen.predicate,chosen.filters.wave) if chosen.predicate else None

    def followed() -> tuple[Selection, ResolvedCohort | None]:
        """The baseline that `/cohort` and the trajectory routes follow: the active cohort at its own wave, narrowed by
        the request's filters there, else the people the filters select in the request's wave."""
        active=active_cohort()
        current=filters()
        return requested(current if active is None else current.at_wave(active.wave)),active

    def session_revision(summaries: tuple[SavedSummary, ...]) -> str:
        content=app.json.dumps(summaries,separators=(',', ':'),sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()

    def render_page(page: str, wire: PageData, compare: dict[str, object] | None = None) -> Response:
        active=active_cohort()
        extra={} if compare is None else {'compare':compare}
        return app.json.response(page=page,data=wire,
            metadata_version=metadata_version,active_cohort_id=active.ref.id if active else None,
            session_revision=session_revision(saved_summaries()),**extra)

    def redirect_page(target: str) -> Response:
        return app.json.response(redirect=target)

    @app.after_request
    def remember_cohort(response: Response) -> Response:
        if request.endpoint in METADATA_ENDPOINTS and response.status_code<400:
            return response
        response.vary.add('Accept')
        if response.is_json:
            response.headers['Cache-Control']='no-store'
        if 'cohort_id' in request.args and COHORT not in request.args and response.status_code<400:
            if request.args['cohort_id']:
                response.set_cookie('nids_cohort',request.args['cohort_id'],httponly=True,samesite='Lax',max_age=30*86400)
            else:
                response.delete_cookie('nids_cohort')
        return response

    @app.get('/metadata')
    def metadata_manifest() -> Response:
        response=app.json.response(version=metadata_version,url=url_for('metadata_versioned',version=metadata_version))
        response.headers['Cache-Control']='no-cache'
        return response

    @app.get('/metadata/<version>')
    def metadata_versioned(version: str) -> Response:
        if version!=metadata_version:
            abort(404,description='This survey metadata version is unavailable.')
        use_gzip=request.accept_encodings['gzip']>0
        response=Response(metadata_gzip if use_gzip else metadata_json,mimetype='application/json')
        if use_gzip:
            response.headers['Content-Encoding']='gzip'
        response.vary.add('Accept-Encoding')
        response.headers['Cache-Control']='public, max-age=31536000, immutable'
        response.set_etag(metadata_version,weak=True)
        return response.make_conditional(request)

    @app.get('/session')
    def session() -> Response:
        summaries=saved_summaries()
        identifier=legacy_cohort_id()
        return app.json.response(active_cohort=next((saved for saved in summaries if saved.identifier==identifier),None),
            saved_cohorts=summaries,revision=session_revision(summaries))

    def filters() -> Filters:
        try:
            return Filters.parse(request.args)
        except (ValueError,TypeError) as error:
            abort(400,description=str(error))

    def positive_parameter(name: str, default: int = 1) -> int:
        try:
            value = int(request.args.get(name,str(default)))
            if not 1 <= value <= 2**53-1:
                raise ValueError(f'{name} must be a positive whole number.')
            return value
        except ValueError as error:
            abort(400,description=str(error))

    def text_parameter(name: str) -> str:
        value = request.args.get(name,'').strip()
        if len(value)>160:
            abort(400,description=f'{name} must be no longer than 160 characters.')
        return value

    def selected_module(allowed: tuple[Module, ...], default: Module) -> Module:
        try:
            selected = Module(request.args.get('module',default.value))
            if selected not in allowed:
                raise ValueError('Choose a module available on this page.')
            return selected
        except ValueError as error:
            abort(400,description=str(error))

    def selected_sort() -> Sort:
        try:
            return Sort(request.args.get('sort','pid'))
        except ValueError:
            abort(400,description='Choose a valid person-list sort order.')

    def follow_state(parameter: str = 'state') -> EmploymentState | None:
        value = request.args.get(parameter,'all')
        try:
            return None if value=='all' else EmploymentState(value)
        except ValueError:
            abort(400,description='Choose a valid follow-up employment group.')

    def person_navigation_context(current: Filters) -> dict[str,str]:
        context: dict[str,str]={}
        try:
            context['domain']=domains.get_domain(request.args.get('domain','finances')).id
        except DomainNotFound:
            abort(400,description='Choose one of the person domains.')
        if 'cohort_wave' in request.args:
            baseline=positive_parameter('cohort_wave')
            follow=positive_parameter('cohort_follow',current.wave)
            if baseline not in range(1,5) or follow not in range(1,5):
                abort(400,description='Choose valid baseline and follow-up waves for the return link.')
            state=follow_state('cohort_state')
            context.update(cohort_wave=str(baseline),cohort_follow=str(follow),cohort_state=state.value if state else 'all')
        if 'from_household' in request.args:
            household=positive_parameter('from_household')
            wave=positive_parameter('from_wave')
            residents=request.args.get('from_residents','1')
            if wave not in range(1,5):
                abort(400,description='The source household wave must be between 1 and 4.')
            if residents not in ('0','1'):
                abort(400,description='Choose a valid source household residency view.')
            context.update(from_household=str(household),from_wave=str(wave),from_residents=residents)
        return context

    def person_url(pid: int, current: Filters, from_household: int | None = None, from_wave: int | None = None, from_residents: str | None = None) -> str:
        return url_for('person',pid=pid,**current.query(from_household=from_household,from_wave=from_wave,from_residents=from_residents))

    def household_url(wave: int, hhid: int, current: Filters, residents: str | None = None) -> str:
        return url_for('household',wave=wave,hhid=hhid,**current.query(wave=None,residents=residents))

    @app.get('/saved-cohorts')
    def saved_cohorts() -> Response:
        current=filters()
        return render_page('saved_cohorts',SavedCohortsData(current))

    @app.post('/saved-cohorts')
    def save_cohort() -> Response:
        """Saves the selection as a snapshot cohort. Saving inside an active cohort is refused rather than done without it:
        the cohorts store keeps the people a rule selects, and a selection within a cohort is a set intersection."""
        if active_cohort() is not None:
            abort(400,description='Clear the active cohort before saving a selection as a new cohort.')
        try:
            baseline=Filters.parse(request.form)
        except (ValueError,TypeError) as error:
            abort(400,description=str(error))
        chosen=select(baseline,request.form.getlist('f'))
        try:
            saved=cohorts.create(request.form.get('name',''),CohortKind.SNAPSHOT,Definition(baseline.wave,chosen.predicate))
        except (InvalidCohortRequest,CohortConflict) as error:
            abort(400,description=error.message)
        response=redirect_page(url_for('cohort',cohort_id=saved.ref.id))
        response.set_cookie('nids_cohort',saved.ref.id,httponly=True,samesite='Lax',max_age=30*86400)
        return response

    @app.post('/saved-cohorts/activate')
    def activate_cohort() -> Response:
        identifier=request.form.get('cohort_id','')
        if identifier and not any(saved.identifier==identifier for saved in saved_summaries()):
            abort(404,description='Saved cohort not found.')
        target=request.form.get('return_to','/')
        if not target.startswith('/') or target.startswith('//') or '\\' in target:
            abort(400,description='Choose a local return page.')
        response=redirect_page(target)
        if identifier:
            response.set_cookie('nids_cohort',identifier,httponly=True,samesite='Lax',max_age=30*86400)
        else:
            response.delete_cookie('nids_cohort')
        return response

    @app.get('/')
    def overview() -> Response:
        current = filters()
        chosen = requested(current)
        sort = selected_sort()
        other = versus()
        compare = None
        if other is not None:  # the summary cards only; the people list is not compared
            with Dataset(scope_ids=members_of(other),selected=matching(chosen)) as data:
                compare = compare_json(other,{'summary':data.summary(current.wave)})
        with dataset(chosen) as data:
            summary = data.summary(current.wave)
            pages = max(1,(summary.total+PAGE_SIZE-1)//PAGE_SIZE)
            page = min(positive_parameter('page'),pages)
            people=data.people(current.wave,PAGE_SIZE,(page-1)*PAGE_SIZE,sort)
            return render_page('overview',OverviewData(current,sort,summary,people,page,pages,chosen.data),compare)

    def narrowed(members: frozenset[int] | None, chosen: Selection) -> frozenset[int] | None:
        """The people the filters select, within `members`; None means everyone."""
        selected=matching(chosen)
        if members is None:
            return None if selected is None else frozenset(selected)
        return members if selected is None else members&frozenset(selected)

    def population(chosen: Selection) -> frozenset[int] | None:
        """The people the filters select, within the active cohort; None means everyone."""
        active=active_cohort()
        return narrowed(active.members if active else None,chosen)

    @app.get('/distribution')
    def distribution() -> Response:
        current=filters()
        chosen=requested(current)
        key=request.args.get('concept','').strip()
        by=request.args.get('by','').strip()
        if not key:
            abort(400,description='Choose a concept to chart.')
        persons=population(chosen)
        other=versus()
        try:
            if other is not None:  # both sides on one axis; the filters narrow both
                persons_b=narrowed(other.members,chosen)
                if by:
                    found=distributions.compare_crosstab(key,by,current.wave,persons,persons_b,chosen.predicate)
                    return app.json.response({**crosstab_json(found.a,rules),'compare':compare_json(other,crosstab_side_json(found.b))})
                compared=distributions.compare_distribution(key,current.wave,persons,persons_b,chosen.predicate)
                return app.json.response({**distribution_json(compared.a,rules),'compare':compare_json(other,side_json(compared))})
            if by:
                return app.json.response(crosstab_json(distributions.crosstab(key,by,current.wave,persons,chosen.predicate),rules))
            return app.json.response(distribution_json(distributions.distribution(key,current.wave,persons,chosen.predicate),rules))
        except ConceptNotFound as error:
            abort(400,description=f'No concept is called {error.args[0]!r}.')

    @app.get('/members')
    def members() -> Response:
        """One page of the people in scope (docs/design/phase4.md §7.3), as positional rows. It reads `cohort=` only:
        the legacy cookie never scopes this endpoint. Rows come from the legacy listing until a `people` module exists."""
        active=scope(request,cohorts).a
        if 'wave' not in request.args and active is None:
            abort(400,description='Choose a wave, or a cohort whose wave is used.')
        current=filters() if 'wave' in request.args else filters().at_wave(active.wave)
        chosen=requested(current)
        size_text=request.args.get('size','50')
        if not size_text.isascii() or not size_text.isdecimal() or int(size_text)>200:
            abort(400,description='size must be a whole number from 0 to 200.')
        size=int(size_text)
        requested_page=positive_parameter('page')
        sort=selected_sort()
        with Dataset(scope_ids=members_of(active),selected=matching(chosen)) as data:
            total=data.summary(current.wave).total
            pages=-(-total//size) if size else 0
            page=min(requested_page,max(pages,1))
            people=data.people(current.wave,size,(page-1)*size,sort) if size else []
        without_record=len(active.members-frozenset(rules.matching_people(None,current.wave))) if active else 0
        return app.json.response(cohort=ref_json(active.ref) if active else None,wave=current.wave,total=total,
            without_record=without_record,page=page,pages=pages,size=size,columns=MEMBER_COLUMNS,
            rows=[list(astuple(person)) for person in people])

    def quality_scope() -> frozenset[int]:
        """The population `/members` reads: the cohort's members, or everyone, with a record in the wave and matching the
        filters there."""
        active=scope(request,cohorts).a
        if 'wave' not in request.args and active is None:
            abort(400,description='Choose a wave, or a cohort whose wave is used.')
        current=filters() if 'wave' in request.args else filters().at_wave(active.wave)
        selected=frozenset(rules.matching_people(requested(current).predicate,current.wave))
        return selected&active.members if active else selected

    app.register_blueprint(quality_routes(quality,quality_scope))

    @app.get('/lookup')
    def lookup() -> Response:
        current = filters()
        try:
            kind = LookupKind(request.args.get('kind','person'))
        except ValueError:
            abort(400,description='Choose person or household lookup.')
        text = request.args.get('identifier','').strip()
        if re.fullmatch(r'[0-9]{1,16}',text) is None:
            abort(400,description=f'Enter a {kind.value} ID using digits only.')
        identifier = int(text)
        with dataset() as data:
            if kind==LookupKind.PERSON:
                if not data.has_person(identifier):
                    abort(404,description=f'Person {identifier} is not in this dataset.')
                return redirect_page(person_url(identifier,current))
            if data.household(current.wave,identifier) is None:
                abort(404,description=f'Household {identifier} was not found in wave {current.wave}.')
            return redirect_page(household_url(current.wave,identifier,current))

    @app.get('/concepts/<key>/coverage')
    def concept_coverage(key: str) -> Response:
        try:
            coverage = distributions.coverage(key)
        except ConceptNotFound:
            abort(404,description=f'No concept is called {key!r}.')
        return app.json.response(key=key,waves=coverage)

    @app.get('/concepts/search')
    def concept_search() -> Response:
        limit=positive_parameter('limit',20)
        if limit>100:
            abort(400,description='limit must be at most 100.')
        return app.json.response(concepts.search(text_parameter('q'),limit))

    @app.get('/concepts/<key>')
    def concept(key: str) -> Response:
        try:
            found=concepts.get_concept(key)
        except ConceptNotFound:
            abort(404,description=f'No concept is called {key!r}.')
        return app.json.response(concept_detail(found,concepts.bound_waves(key)))

    def domain_body(allowed: frozenset[str]) -> dict[str, object]:
        body=request.get_json(silent=True)
        if not isinstance(body,dict):
            abort(400,description='Send the domain as a JSON object.')
        unknown=sorted(set(body)-allowed)
        if unknown:
            abort(400,description=f'Unknown domain fields: {", ".join(unknown)}.')
        return body

    def body_text(body: dict[str, object], name: str) -> str | None:
        value=body.get(name)
        if value is not None and not isinstance(value,str):
            abort(400,description=f'{name} must be text.')
        return value

    def body_keys(body: dict[str, object]) -> list[str] | None:
        value=body.get('concepts')
        if value is not None and not (isinstance(value,list) and all(isinstance(key,str) for key in value)):
            abort(400,description='concepts must be a list of concept keys.')
        return value

    @app.get('/domains')
    def domain_list() -> Response:
        return app.json.response(domains.list_domains())

    @app.post('/domains')
    def domain_create() -> Response:
        body=domain_body(frozenset({'name','concepts','duplicate_of'}))
        name=body_text(body,'name')
        keys=body_keys(body)
        original=body_text(body,'duplicate_of')
        if name is not None and original is not None and keys is None:
            return app.json.response(domains.duplicate_domain(original,name)),201
        if name is not None and keys is not None and original is None:
            return app.json.response(domains.create_domain(name,keys)),201
        abort(400,description='Send a name with either concepts or duplicate_of.')

    @app.put('/domains/<identifier>')
    def domain_update(identifier: str) -> Response:
        body=domain_body(frozenset({'name','concepts'}))
        return app.json.response(domains.update_domain(identifier,name=body_text(body,'name'),concepts=body_keys(body)))

    @app.delete('/domains/<identifier>')
    def domain_delete(identifier: str) -> Response:
        domains.delete_domain(identifier)
        return Response(status=204)

    @app.errorhandler(InvalidDomain)
    def invalid_domain(error: InvalidDomain) -> tuple[Response,int]:
        return app.json.response(error=dict(status=400,message=str(error))),400

    @app.errorhandler(DomainNotFound)
    def domain_not_found(error: DomainNotFound) -> tuple[Response,int]:
        return app.json.response(error=dict(status=404,message=str(error))),404

    @app.errorhandler(DomainConflict)
    def domain_conflict(error: DomainConflict) -> tuple[Response,int]:
        return app.json.response(error=dict(status=409,message=str(error))),409

    @lru_cache(maxsize=4)
    def saved_history(wave: int, texts: tuple[str, ...], members: frozenset[int] | None) -> CohortHistory:
        # Survey data and cohort members stay immutable while the app runs. The baseline is the people the canonical
        # filters `texts` select in `wave`, within a cohort's `members` if given.
        # `cohort_history` follows every one of `scope_ids`, so the filters narrow the members first.
        predicate=rules.parse_filters(texts)
        selected=rules.matching_people(predicate,wave) if predicate else None
        if members is None:
            dataset=Dataset(selected=selected)
        else:
            dataset=Dataset(scope_ids=tuple(sorted(members if selected is None else members&frozenset(selected))))
        with dataset as data:
            return cohort_history(data,wave)

    @app.get('/cohort')
    def cohort() -> Response:
        chosen,active = followed()
        baseline = chosen.filters
        follow_wave = positive_parameter('follow_wave',4)
        if follow_wave not in range(1,5):
            abort(400,description='Choose an observation wave from 1 to 4.')
        state = follow_state()
        with dataset() as data:
            history = saved_history(baseline.wave,chosen.texts,active.members if active else None)
            records = history.people(follow_wave,state)
            pages = max(1,(len(records)+PAGE_SIZE-1)//PAGE_SIZE)
            page = min(positive_parameter('page'),pages)
            page_records=records[(page-1)*PAGE_SIZE:page*PAGE_SIZE]
            trajectory_values=trajectories(history)
            wire=CohortData(baseline,CohortSummary(history.baseline_wave,history.size,history.snapshots),follow_wave,state,
                baseline_description(baseline,data.outcome_labels(baseline.wave),((f'In cohort {active.ref.name}',) if active else ())+chosen.extra),page_records,len(records),page,pages,
                TrajectoryValues(trajectory_values.waves,tuple((person.pid,tuple(catalog.data.states.index(value) for value in person.states)) for person in trajectory_values.people)),
                chosen.data)
            return render_page('cohort',wire)

    @app.get('/cohort.csv')
    def cohort_export() -> Response:
        chosen,active = followed()
        baseline = chosen.filters
        history = saved_history(baseline.wave,chosen.texts,active.members if active else None)
        def rows() -> Iterator[str]:
            yield '\ufeff'
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow(['baseline_wave','pid','wave','employment_state','employment_code','employment_label',
                             'individual_outcome_code','individual_outcome','link_hhid'])
            yield stream.getvalue(); stream.seek(0); stream.truncate(0)
            for record in history.observations:
                writer.writerow([baseline.wave,record.pid,record.wave,STATE_LABELS[record.state],record.employment_code,
                                 record.employment_label,record.outcome_code,record.outcome,record.hhid])
                yield stream.getvalue(); stream.seek(0); stream.truncate(0)
        response = Response(rows(),mimetype='text/csv')
        response.headers['Content-Disposition'] = f'attachment; filename=nids-baseline-wave-{baseline.wave}-cohort-history.csv'
        response.headers['Cache-Control'] = 'no-store'
        return response

    def trajectory_cohort() -> tuple[Cohort, PredicateData]:
        """The trajectory cohort of the request, as `/cohort` reads it (`followed`)."""
        chosen,_=followed()
        return Cohort(chosen.filters.wave,population(chosen)),chosen.data

    def trajectory_versus(cohort: Cohort) -> Versus | None:
        """Side B: the `vs` cohort narrowed by the same filters, followed from side A's baseline wave."""
        other=versus()
        if other is None:
            return None
        chosen,active=followed()
        return Versus(Cohort(cohort.baseline_wave,narrowed(other.members,chosen)),active.ref if active else None,other.ref)

    app.register_blueprint(trajectories_blueprint(trajectory_facade,trajectory_cohort,trajectory_versus,rules))

    def timeline_cell(observation: Observation | None) -> object:
        if observation is None:
            return None
        if observation.missing is not None:
            return {'missing':observation.missing.value}
        return observation.state if observation.state is not None else observation.value

    def timeline_row(row: TimelineRow) -> dict[str, object]:
        if row.cells is None:
            return {'concept':row.concept,'removed':True}
        return {'concept':row.concept,'cells':[timeline_cell(cell) for cell in row.cells]}

    @app.get('/people/<int:pid>/timeline')
    def person_timeline(pid: int) -> Response:
        selected_domain=domains.get_domain(request.args.get('domain','finances'))
        wave=filters().wave
        try:
            found=trajectory_facade.timeline(pid,selected_domain.concepts)
        except PersonNotFound as error:
            abort(404,description=str(error))
        rows=[timeline_row(row) for row in found.rows]
        shown=[row.concept for row in found.rows if row.cells is not None]
        automatic={concept.key: concept for concept in map(concepts.get_concept,shown) if concept.provenance is Provenance.AUTOMATIC}
        described={key: {'title':concept.title,'kind':concept.kind.value,'unit':concept.unit,
            'states':[{'key':state.key,'label':state.label} for state in concept.states]} for key,concept in automatic.items()}
        detail=None
        cell=request.args.get('cell')
        if cell is not None:
            if cell not in {row.concept for row in found.rows}:
                abort(400,description=f'{cell!r} is not a row of this timeline.')
        if cell in shown:
            active=active_cohort()
            card=domains.card(cell,wave,pid=pid,hhid=found.waves[wave-1].hhid,
                persons=active.members if active else None,cohort_name=active.ref.name if active else None)
            detail={'card':WireIndicatorCard(card.concept,catalog.by_field[(wave,card.source.module.value,card.source.column)] if card.source else None,
                card.value,card.raw,card.available,card.population,card.total,card.excluded,card.numeric,card.categories,
                card.same_percent,card.explanation),'indicator':indicator_metadata(concepts.get_concept(cell))}
        return app.json.response(pid=pid,domain=selected_domain.id,
            waves=[{'wave':status.wave,'status':status.status,'hhid':status.hhid} for status in found.waves],
            rows=rows,concepts=described,detail=detail,flags=person_flags(pid))

    def person_flags(pid: int) -> list[dict[str, object]]:
        """The person's raised data-quality flags, each with its concept's cells in the timeline's encoding."""
        raised=quality.person(pid)
        if not raised:
            return []
        cells={row.concept: row.cells for row in trajectory_facade.timeline(pid,tuple(flag.concept for flag in raised)).rows}
        return [{'key':flag.key,'concept':flag.concept,'pairs':[list(pair) for pair in flag.pairs],
                 'cells':[timeline_cell(cell) for cell in cells[flag.concept]]} for flag in raised]

    @app.get('/lookup/suggestions')
    def lookup_suggestions() -> Response:
        current = filters()
        prefix = request.args.get('q','').strip()
        try:
            kind = LookupKind(request.args.get('kind','person'))
        except ValueError:
            abort(400,description='Choose person or household lookup.')
        if prefix and re.fullmatch(r'[0-9]{1,16}',prefix) is None:
            abort(400,description='Search IDs with up to 16 digits.')
        with dataset() as data:
            matches = data.suggestions(kind,prefix,current.wave) if len(prefix)>=2 else []
        response = app.json.response([dict(identifier=match.identifier,detail=match.detail) for match in matches])
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/search/suggestions')
    def text_suggestions() -> Response:
        query=text_parameter('q')
        scope=request.args.get('scope','variables')
        if scope not in ('variables','fields'):
            abort(400,description='Choose variable or field suggestions.')
        module_text=request.args.get('module','all')
        try:
            module=None if module_text=='all' else Module(module_text)
        except ValueError:
            abort(400,description='Choose a valid source module.')
        if scope=='fields':
            wave=filters().wave
        else:
            wave_text=request.args.get('catalog_wave','all')
            if wave_text not in ('all','1','2','3','4'):
                abort(400,description='Choose a valid source wave.')
            wave=None if wave_text=='all' else int(wave_text)
        with Dataset() as data:
            _,variables=data.variables(query,wave,module,8) if len(query)>=2 else (0,[])
        response=app.json.response(metadata_version=metadata_version,variables=[variable_id(variable) for variable in variables])
        response.headers['Cache-Control']='no-store';return response

    @app.get('/people/<int:pid>')
    def person(pid: int) -> Response:
        current = filters()
        navigation=person_navigation_context(current)
        selected_domain=domains.get_domain(navigation['domain'])
        selected = selected_module(PERSON_MODULES,Module.INDIVIDUAL)
        search = text_parameter('field')
        with dataset() as data:
            history = data.history(pid)
            if not history:
                abort(404,description=f'Person {pid} is not in this dataset.')
            current_observation = history[current.wave-1]
            household_memberships = data.memberships(pid,current.wave)
            roster_hhid = positive_parameter('roster_hhid') if 'roster_hhid' in request.args else (household_memberships[0][1] if household_memberships else None)
            if selected==Module.ROSTER and roster_hhid is None:
                exists,fields = False,[]
            else:
                exists,fields = data.fields(current.wave,pid,selected,search,roster_hhid)
            if not exists and 'module' not in request.args and roster_hhid is not None:
                selected = Module.ROSTER
                exists,fields = data.fields(current.wave,pid,selected,search,roster_hhid)
            context_hhid = current_observation.person.hhid if current_observation.person else None
            context_source = 'link-file household' if context_hhid is not None else 'roster association'
            if context_hhid is None:
                if 'roster_hhid' in request.args and roster_hhid in {entry[1] for entry in household_memberships}:
                    context_hhid = roster_hhid
                elif len(household_memberships)==1:
                    context_hhid = household_memberships[0][1]
            wire=PersonData(current,pid,history,household_memberships,selected,search,roster_hhid,exists,
                field_values(fields),selected_domain.id,context_hhid,context_source,navigation,
                domains.list_domains(),domain_indicators(selected_domain,concepts))
            return render_page('person',wire)

    @app.get('/people/<int:pid>/households')
    def person_households(pid: int) -> Response:
        current=filters()
        navigation=person_navigation_context(current)
        residency=request.args.get('residents','0')
        if residency not in ('0','1'):
            abort(400,description='Choose residents or everyone listed.')
        requested_hhid=positive_parameter('hhid') if 'hhid' in request.args else None
        with dataset() as data:
            history=data.household_history(pid)
            if not history:
                abort(404,description=f'Person {pid} is not in this dataset.')
            snapshot=history[current.wave-1]
            if requested_hhid is not None and requested_hhid not in {household.hhid for household in snapshot.households}:
                abort(400,description='Choose one of this person’s recorded household associations in the selected wave.')
            snapshots: list[FamilySnapshot]=[]
            for observation in history:
                for association in observation.households:
                    for residents in RESIDENCY_VIEWS:
                        graph,layout=household_layout(data,observation.wave,association.hhid,residents=='1')
                        snapshots.append(FamilySnapshot(observation.wave,association.hhid,residents,graph,layout))
            snapshot_values,tables,layouts=story_snapshots(snapshots,catalog)
            wire=StoryData(current,pid,history,snapshot_values,tables,layouts,navigation)
            return render_page('person_households',wire)

    @app.get('/households/<int:wave>/<int:hhid>')
    def household(wave: int, hhid: int) -> Response:
        if wave not in range(1,5):
            abort(404,description='Households are available in waves 1 to 4.')
        current = filters().at_wave(wave)
        selected = selected_module(HOUSEHOLD_MODULES,Module.HOUSEHOLD)
        search = text_parameter('field')
        residency = request.args.get('residents','1')
        if residency not in ('0','1'):
            abort(400,description='Choose residents or everyone listed.')
        with dataset() as data:
            record = data.household(wave,hhid)
            if record is None:
                abort(404,description=f'Household {hhid} was not found in wave {wave}.')
            all_members = data.members(wave,hhid)
            members = [member for member in all_members if member.resident or residency=='0']
            exists,fields = data.fields(wave,hhid,selected,search)
            family,layout=household_layout(data,wave,hhid,residency=='1')
            transitions=data.transitions(wave,hhid)
            builder=FamilyTableBuilder(catalog)
            family_values=builder.graph(wave,family)
            wire=HouseholdData(current,wave,hhid,record,members,len(all_members),sum(m.resident for m in all_members),residency,
                family_values,builder.tables,layout,transitions,selected,search,exists,field_values(fields))
            return render_page('household',wire)

    def household_domain() -> str:
        """The domain a household page shows by default: the first with a household concept."""
        for entry in domains.list_domains():
            for key in entry.concepts:
                try:
                    if concepts.get_concept(key).entity is Entity.HOUSEHOLD:
                        return entry.id
                except ConceptNotFound:
                    continue
        abort(404,description='No domain has a household concept.')

    def known_household(data: Dataset, wave: int, hhid: int) -> None:
        if wave not in range(1,5):
            abort(404,description='Households are available in waves 1 to 4.')
        if data.household(wave,hhid) is None:
            abort(404,description=f'Household {hhid} was not found in wave {wave}.')

    @app.get('/households/<int:wave>/<int:hhid>/cards')
    def household_cards(wave: int, hhid: int) -> Response:
        with dataset() as data:
            known_household(data,wave,hhid)
        domain=domains.get_domain(request.args.get('domain') or household_domain())
        active=active_cohort()
        cards=domains.household_cards(domain.id,wave,hhid=hhid,persons=active.members if active else None,
            cohort_name=active.ref.name if active else None)
        wire=[WireIndicatorCard(card.concept,catalog.by_field[(wave,card.source.module.value,card.source.column)] if card.source else None,
            card.value,card.raw,card.available,card.population,card.total,card.excluded,card.numeric,card.categories,
            card.same_percent,card.explanation) for card in cards]
        found=[concepts.get_concept(card.concept) for card in cards]
        indicators={concept.key: indicator_metadata(concept) for concept in found if concept.provenance is Provenance.AUTOMATIC}
        return app.json.response(domain=domain.id,cards=wire,indicators=indicators)

    @app.get('/households/<int:wave>/<int:hhid>/filmstrip')
    def household_filmstrip(wave: int, hhid: int) -> Response:
        residency=request.args.get('residents','1')
        if residency not in RESIDENCY_VIEWS:
            abort(400,description='Choose residents or everyone listed.')
        with dataset() as data:
            known_household(data,wave,hhid)
            frames=households.filmstrip(wave,hhid)
            snapshots=[FamilySnapshot(frame.wave,frame.hhid,residency,*household_layout(data,frame.wave,frame.hhid,residency=='1'))
                for frame in frames if frame.hhid is not None]
        values,tables,layouts=story_snapshots(snapshots,catalog)
        shown={value.wave: value for value in values}
        wire=[{'wave':frame.wave,'hhid':None} if frame.hhid is None else
            {'wave':frame.wave,'hhid':frame.hhid,'shared':frame.shared,'family':shown[frame.wave].family,'layout':shown[frame.wave].layout}
            for frame in frames]
        return app.json.response(frames=wire,family_tables=tables,layouts=layouts)

    @app.get('/variables')
    def variables() -> Response:
        search = text_parameter('q')
        wave_text = request.args.get('catalog_wave','all')
        if wave_text not in ('all','1','2','3','4'):
            abort(400,description='Choose a valid dictionary wave.')
        catalog_wave = None if wave_text=='all' else int(wave_text)
        module_text = request.args.get('module','all')
        try:
            module = None if module_text=='all' else Module(module_text)
        except ValueError:
            abort(400,description='Choose a valid dictionary module.')
        page = positive_parameter('page')
        with dataset() as data:
            total,records = data.variables(search,catalog_wave,module,60,(page-1)*60)
            current=filters()
            wire=VariablesData(current,search,wave_text,module_text,tuple(variable_id(record) for record in records),total,page,max(1,(total+59)//60))
            return render_page('variables',wire)

    @app.get('/export.csv')
    def export() -> Response:
        current = filters()
        chosen = requested(current)
        selected = matching(chosen)
        sort = selected_sort()
        active = active_cohort()
        def rows() -> Iterator[str]:
            yield '\ufeff'
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow(['wave','pid','age_years','gender','education','employment','link_hhid',
                             'individual_outcome','household_residents','nominal_monthly_household_income_full_imputations'])
            yield stream.getvalue(); stream.seek(0); stream.truncate(0)
            with Dataset(scope_ids=members_of(active),cohort_name=active.ref.name if active else None,
                         selected=selected) as data:
                for record in data.people(current.wave,limit=None,sort=sort):
                    writer.writerow([current.wave,*asdict(record).values()])
                    yield stream.getvalue(); stream.seek(0); stream.truncate(0)
        response = Response(rows(),mimetype='text/csv')
        response.headers['Content-Disposition'] = f'attachment; filename=nids-wave-{current.wave}-people.csv'
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/health')
    def health() -> dict[str,str]:
        with dataset() as data:
            data.db.execute('SELECT 1 FROM persons LIMIT 1').fetchone()
        return {'status':'ok','database':'read-only'}

    @app.errorhandler(HTTPException)
    def request_error(error: HTTPException) -> tuple[Response,int]:
        if isinstance(error,FilterError):
            return app.json.response(error=dict(status=error.code,message=error.description),issues=error.issues),error.code
        return app.json.response(error=dict(status=error.code or 500,message=error.description)),error.code or 500

    if warm:
        database.person_ids()
        concepts.search('',100)  # the automatic concepts of the largest search page
        saved_history(1,(),None)  # the default cohort baseline
        quality.counts(None)  # the data-quality flag index
    return app
