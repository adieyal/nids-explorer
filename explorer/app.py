"""Local browser routes. All analysis uses the same cohort filters and read-only data."""
from __future__ import annotations

import csv
import hashlib
import gzip
from dataclasses import asdict
import io
import re
from pathlib import Path
from typing import Iterator, Unpack
from weakref import finalize
from functools import lru_cache

from flask import Flask, Response, abort, redirect, render_template, request, url_for, g
from werkzeug.exceptions import HTTPException

from .data import (Dataset, Filters, Gender, Employment, Outcome, Module, Sort, LookupKind, MODULE_LABELS,
                   PERSON_MODULES, HOUSEHOLD_MODULES)
from .domains import Domain, DOMAINS, domain_cards
from .cohorts import EmploymentState, STATE_LABELS, baseline_description, cohort_history, trajectories, CohortHistory
from .saved import CohortStore, SavedCohort, SavedSummary, STORE_PATH
from .family import household_family, family_svg
from .api import CohortSummary, FamilySnapshot, PageContext, RESIDENCY_VIEWS
from .protocol import (MetadataCatalog, PageData, OverviewData, PersonData, StoryData, HouseholdData,
                       CohortData, VariablesData, SavedCohortsData, TrajectoryValues, FamilyTableBuilder,
                       field_values, indicator_values, story_snapshots, variable_id)
from .layout import family_layout

PAGE_SIZE = 40

def create_app(store_path: Path = STORE_PATH) -> Flask:
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 16_384
    store = CohortStore(store_path)
    # Retain DuckDB's database/catalog cache between requests. Each request still
    # opens its own connection, with its own temporary saved-cohort table.
    database = Dataset()
    finalize(app,database.close)
    catalog=MetadataCatalog(database)
    catalog_json=app.json.dumps(catalog.data,separators=(',', ':'),sort_keys=True)
    metadata_version=hashlib.sha256(catalog_json.encode()).hexdigest()
    metadata_json='{"version":'+app.json.dumps(metadata_version)+','+catalog_json[1:]
    metadata_gzip=gzip.compress(metadata_json.encode(),mtime=0)

    @app.before_request
    def resolve_cohort() -> None:
        if request.endpoint in ('metadata_manifest','metadata_versioned'):
            return
        identifier=request.args.get('cohort_id',request.cookies.get('nids_cohort',''))
        g.active_cohort=store.get(identifier) if identifier else None
        if 'cohort_id' in request.args and identifier and g.active_cohort is None:
            abort(404,description='Saved cohort not found.')

    def active_cohort() -> SavedCohort | None:
        return g.get('active_cohort')

    def dataset() -> Dataset:
        saved=active_cohort()
        return Dataset(scope_ids=saved.members if saved else None,cohort_name=saved.summary.name if saved else None)

    def wants_json() -> bool:
        return request.accept_mimetypes.best == 'application/json'

    def session_revision(summaries: tuple[SavedSummary, ...]) -> str:
        content=app.json.dumps(summaries,separators=(',', ':'),sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()

    def render_page(template: str, wire: PageData | None = None, **context: Unpack[PageContext]) -> str | Response:
        if not wants_json():
            return render_template(template,**context)
        if wire is None:
            raise ValueError('JSON page responses require an explicit value projection.')
        saved=active_cohort()
        return app.json.response(page=template.removesuffix('.html'),data=wire,
            metadata_version=metadata_version,active_cohort_id=saved.summary.identifier if saved else None,
            session_revision=session_revision(store.summaries()))

    def redirect_page(target: str) -> Response:
        return app.json.response(redirect=target) if wants_json() else redirect(target)

    @app.after_request
    def remember_cohort(response: Response) -> Response:
        if request.endpoint in ('metadata_manifest','metadata_versioned') and response.status_code<400:
            return response
        response.vary.add('Accept')
        if response.is_json:
            response.headers['Cache-Control']='no-store'
        if request.endpoint=='cohort':
            response.vary.add('X-NIDS-Fragment')
            response.headers['Cache-Control']='no-store'
        if 'cohort_id' in request.args and response.status_code<400:
            if active_cohort():
                response.set_cookie('nids_cohort',active_cohort().summary.identifier,httponly=True,samesite='Lax',max_age=30*86400)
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
        saved=active_cohort()
        summaries=store.summaries()
        return app.json.response(active_cohort=saved.summary if saved else None,saved_cohorts=summaries,
            revision=session_revision(summaries))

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
            context['domain']=Domain(request.args.get('domain','finances')).value
        except ValueError:
            abort(400,description='Choose one of the six person domains.')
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

    @app.context_processor
    def common() -> dict[str, object]:
        # Flask's template context is heterogeneous; individual query results are typed records.
        return dict(filters=Filters(),person_url=person_url,household_url=household_url,
                    modules=MODULE_LABELS,person_modules=PERSON_MODULES,household_modules=HOUSEHOLD_MODULES,
                    genders=Gender,employments=Employment,outcomes=Outcome,
                    active_cohort=active_cohort().summary if active_cohort() else None,saved_cohorts=store.summaries())

    @app.get('/saved-cohorts')
    def saved_cohorts() -> str | Response:
        current=filters()
        return render_page('saved_cohorts.html',wire=SavedCohortsData(current),filters=current)

    @app.post('/saved-cohorts')
    def save_cohort() -> Response:
        try:
            baseline=Filters.parse(request.form)
            with dataset() as data:
                members=tuple(person.pid for person in data.people(baseline,limit=None))
            saved=store.save(request.form.get('name',''),baseline,members)
        except ValueError as error:
            abort(400,description=str(error))
        response=redirect_page(url_for('cohort',cohort_id=saved.summary.identifier))
        response.set_cookie('nids_cohort',saved.summary.identifier,httponly=True,samesite='Lax',max_age=30*86400)
        return response

    @app.post('/saved-cohorts/activate')
    def activate_cohort() -> Response:
        identifier=request.form.get('cohort_id','')
        if identifier and store.get(identifier) is None:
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

    @app.template_filter('number')
    def number(value: int | float | None) -> str:
        return f'{value:,.0f}' if value is not None else 'Not recorded'

    @app.template_filter('money')
    def money(value: int | float | None) -> str:
        return f'R{value:,.0f}' if value is not None else 'Not recorded'

    @app.get('/')
    def overview() -> str | Response:
        current = filters()
        sort = selected_sort()
        with dataset() as data:
            summary = data.summary(current)
            pages = max(1,(summary.total+PAGE_SIZE-1)//PAGE_SIZE)
            page = min(positive_parameter('page'),pages)
            people=data.people(current,PAGE_SIZE,(page-1)*PAGE_SIZE,sort)
            return render_page('overview.html',wire=OverviewData(current,sort,summary,people,page,pages),filters=current,sort=sort,summary=summary,people=people,
                                   page=page,pages=pages,coverage=data.coverage(),outcome_labels=data.outcome_labels(current.wave))

    @app.get('/lookup')
    def lookup() -> Response:
        current = filters()
        identifier = positive_parameter('identifier')
        if request.args.get('kind','person')=='person':
            return redirect_page(person_url(identifier,current))
        if request.args.get('kind')=='household':
            return redirect_page(household_url(current.wave,identifier,current))
        abort(400,description='Choose person or household lookup.')

    @lru_cache(maxsize=4)
    def saved_history(baseline: Filters, members: tuple[int,...] | None) -> CohortHistory:
        # Survey data and saved PID snapshots stay immutable while the app runs.
        with Dataset(scope_ids=members) as data:
            return cohort_history(data,baseline)

    @app.get('/cohort')
    def cohort() -> str | Response:
        baseline = active_cohort().summary.baseline if active_cohort() else filters()
        follow_wave = positive_parameter('follow_wave',4)
        if follow_wave not in range(1,5):
            abort(400,description='Choose an observation wave from 1 to 4.')
        state = follow_state()
        with dataset() as data:
            saved = active_cohort()
            history = saved_history(baseline,saved.members if saved else None)
            records = history.people(follow_wave,state)
            pages = max(1,(len(records)+PAGE_SIZE-1)//PAGE_SIZE)
            page = min(positive_parameter('page'),pages)
            page_records=records[(page-1)*PAGE_SIZE:page*PAGE_SIZE]
            if request.headers.get('X-NIDS-Fragment')=='cohort-people' and not wants_json():
                return render_template('cohort_people.html',filters=baseline,follow_wave=follow_wave,
                    selected_state=state,state_labels=STATE_LABELS,records=page_records,
                    record_count=len(records),page=page,pages=pages)
            trajectory_values=trajectories(history)
            wire=CohortData(baseline,CohortSummary(history.baseline_wave,history.size,history.snapshots),follow_wave,state,
                baseline_description(baseline,data.outcome_labels(baseline.wave)),page_records,len(records),page,pages,
                TrajectoryValues(trajectory_values.waves,tuple((person.pid,tuple(catalog.data.states.index(value) for value in person.states)) for person in trajectory_values.people)))
            selected = next(snapshot for snapshot in history.snapshots if snapshot.wave==follow_wave)
            return render_page('cohort.html',wire=wire,filters=baseline,history=history,selected=selected,follow_wave=follow_wave,
                selected_state=state,states=EmploymentState,state_labels=STATE_LABELS,
                conditions=baseline_description(baseline,data.outcome_labels(baseline.wave)),records=records[(page-1)*PAGE_SIZE:page*PAGE_SIZE],
                record_count=len(records),page=page,pages=pages,trajectory_data=trajectory_values)

    @app.get('/cohort.csv')
    def cohort_export() -> Response:
        baseline = active_cohort().summary.baseline if active_cohort() else filters()
        with dataset() as data:
            history = cohort_history(data,baseline)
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
        response = app.json.response([dict(identifier=match.identifier,detail=match.detail) for match in matches] if wants_json() else [asdict(match) for match in matches])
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
        if wants_json():
            response=app.json.response(metadata_version=metadata_version,variables=[variable_id(variable) for variable in variables])
        else:
            response=app.json.response([dict(value=v.name if scope=='fields' else v.source_name,label=v.label) for v in variables])
        response.headers['Cache-Control']='no-store';return response

    @app.get('/people/<int:pid>')
    def person(pid: int) -> str | Response:
        current = filters()
        navigation=person_navigation_context(current)
        cohort_params={key:value for key,value in navigation.items() if key.startswith('cohort_')}
        cohort_back: str | None = None
        if cohort_params:
            cohort_back=url_for('cohort',**current.at_wave(int(cohort_params['cohort_wave'])).query(
                follow_wave=cohort_params['cohort_follow'],state=cohort_params['cohort_state']))
        selected_domain=Domain(navigation['domain'])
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
            from_household=int(navigation['from_household']) if 'from_household' in navigation else None
            from_wave=int(navigation['from_wave']) if from_household else None
            from_residents=navigation.get('from_residents')
            context_hhid = current_observation.person.hhid if current_observation.person else None
            context_source = 'link-file household' if context_hhid is not None else 'roster association'
            if context_hhid is None:
                if 'roster_hhid' in request.args and roster_hhid in {entry[1] for entry in household_memberships}:
                    context_hhid = roster_hhid
                elif len(household_memberships)==1:
                    context_hhid = household_memberships[0][1]
            cards=domain_cards(data,pid,current.wave,context_hhid,selected_domain)
            wire=PersonData(current,pid,history,household_memberships,selected,search,roster_hhid,exists,
                field_values(fields),selected_domain,context_hhid,context_source,indicator_values(selected_domain,cards),cohort_back,navigation)
            return render_page('person.html',wire=wire,filters=current,pid=pid,history=history,current=current_observation,
                memberships=household_memberships,selected_module=selected,field_search=search,roster_hhid=roster_hhid,
                module_exists=exists,fields=fields,from_household=from_household,from_wave=from_wave,from_residents=from_residents,
                domains=DOMAINS,selected_domain=selected_domain,context_hhid=context_hhid,context_source=context_source,
                indicator_cards=cards,cohort_params=cohort_params,cohort_back=cohort_back,navigation_context=navigation)

    @app.get('/people/<int:pid>/households')
    def person_households(pid: int) -> str | Response:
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
            chosen=next((household for household in snapshot.households if household.hhid==requested_hhid),None)
            if chosen is None and len(snapshot.households)==1:
                chosen=snapshot.households[0]
            family=None;diagram=''
            if chosen is not None:
                family=household_family(data,current.wave,chosen.hhid,residency=='1')
                family_context=navigation | dict(from_household=str(chosen.hhid),from_wave=str(current.wave),from_residents=residency)
                urls={node.pid:url_for('person',pid=node.pid,**current.query(**family_context)) for node in family.nodes if node.indexed}
                diagram=family_svg(family,urls,focus_pid=pid) if family.nodes else ''
            snapshots: list[FamilySnapshot]=[]
            if wants_json():
                for observation in history:
                    wave_filters=current.at_wave(observation.wave)
                    for association in observation.households:
                        for residents in RESIDENCY_VIEWS:
                            graph=family if (family is not None and chosen is not None and association.hhid==chosen.hhid and observation.wave==current.wave and residents==residency) else household_family(data,observation.wave,association.hhid,residents=='1')
                            context=navigation | dict(from_household=str(association.hhid),from_wave=str(observation.wave),from_residents=residents)
                            urls={node.pid:url_for('person',pid=node.pid,**wave_filters.query(**context)) for node in graph.nodes if node.indexed}
                            svg=diagram if graph is family else (family_svg(graph,urls,focus_pid=pid) if graph.nodes else '')
                            snapshots.append(FamilySnapshot(observation.wave,association.hhid,residents,graph,svg))
            wire=None
            if wants_json():
                snapshot_values,tables,layouts=story_snapshots(snapshots,catalog)
                wire=StoryData(current,pid,history,snapshot_values,tables,layouts,navigation)
            return render_page('person_households.html',wire=wire,filters=current,pid=pid,history=history,snapshot=snapshot,snapshots=snapshots,
                chosen=chosen,wave=current.wave,residency=residency,family=family,family_diagram=diagram,navigation_context=navigation,family_focus_pid=pid)

    @app.get('/households/<int:wave>/<int:hhid>')
    def household(wave: int, hhid: int) -> str | Response:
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
            family=household_family(data,wave,hhid,residency=='1')
            family_urls={node.pid:person_url(node.pid,current,hhid,wave,residency) for node in family.nodes if node.indexed}
            diagram=family_svg(family,family_urls) if family.nodes else ''
            transitions=data.transitions(wave,hhid)
            wire=None
            if wants_json():
                builder=FamilyTableBuilder(catalog)
                family_values=builder.graph(wave,family)
                wire=HouseholdData(current,wave,hhid,record,members,len(all_members),sum(m.resident for m in all_members),residency,
                    family_values,builder.tables,family_layout(diagram),transitions,selected,search,exists,field_values(fields))
            return render_page('household.html',wire=wire,filters=current,wave=wave,hhid=hhid,record=record,
                members=members,total_members=len(all_members),resident_count=sum(m.resident for m in all_members),
                residency=residency,family=family,family_diagram=diagram,transitions=transitions,selected_module=selected,
                field_search=search,module_exists=exists,fields=fields)

    @app.get('/variables')
    def variables() -> str | Response:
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
            return render_page('variables.html',wire=wire,filters=current,search=search,catalog_wave=wave_text,selected_module=module_text,
                records=records,total=total,page=page,pages=max(1,(total+59)//60))

    @app.get('/export.csv')
    def export() -> Response:
        current = filters()
        sort = selected_sort()
        saved = active_cohort()
        def rows() -> Iterator[str]:
            yield '\ufeff'
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow(['wave','pid','age_years','gender','education','employment','link_hhid',
                             'individual_outcome','household_residents','nominal_monthly_household_income_full_imputations'])
            yield stream.getvalue(); stream.seek(0); stream.truncate(0)
            with Dataset(scope_ids=saved.members if saved else None,cohort_name=saved.summary.name if saved else None) as data:
                for record in data.people(current,limit=None,sort=sort):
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
    def request_error(error: HTTPException) -> tuple[str | Response,int]:
        # Error pages must render even when the query string itself is invalid.
        if wants_json():
            return app.json.response(error=dict(status=error.code or 500,message=error.description)),error.code or 500
        return render_template('error.html',filters=Filters(),error=error),error.code or 500

    return app
