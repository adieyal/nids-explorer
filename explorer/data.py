"""Cohorts, profiles and source definitions from the read-only NIDS database."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import StrEnum
import json
import math
from pathlib import Path
from types import TracebackType
from typing import Mapping

import duckdb

DATABASE = Path(__file__).resolve().parents[1] / 'data/derived/nids.duckdb'
type Scalar = str | int | float | date | datetime | None

class Gender(StrEnum):
    ALL = 'all'
    MALE = '1'
    FEMALE = '2'
    UNKNOWN = 'unknown'

class Employment(StrEnum):
    ALL = 'all'
    INACTIVE = '0'
    DISCOURAGED = '1'
    UNEMPLOYED = '2'
    ALL_UNEMPLOYED = 'unemployed'
    EMPLOYED = '3'
    UNKNOWN = 'unknown'

class Outcome(StrEnum):
    ALL = 'all'
    SUCCESS = '1'
    REFUSED = '2'
    HOUSEHOLD_NONRESPONSE = '3'
    NOT_LOCATED = '4'
    NOT_TRACKED = '5'
    HOUSEHOLD_DECEASED = '6'
    OUTSIDE_SA = '7'
    DECEASED = '8'
    PRIOR_DECEASED = '9'
    NOT_CORESIDENT = '10'
    MISSING = 'missing'

class Module(StrEnum):
    INDIVIDUAL = 'individual_derived'
    ADULT = 'adult'
    CHILD = 'child'
    PROXY = 'proxy'
    ADMIN = 'admin'
    ROSTER = 'household_membership'
    HOUSEHOLD = 'household_derived'
    HOUSEHOLD_QUESTIONNAIRE = 'household_questionnaire'
    LINK = 'link'

class Sort(StrEnum):
    PID = 'pid'
    AGE = 'age'
    INCOME = 'income'

class LookupKind(StrEnum):
    PERSON = 'person'
    HOUSEHOLD = 'household'

@dataclass(frozen=True)
class Suggestion:
    identifier: int
    label: str
    detail: str

MODULE_LABELS = {
    Module.INDIVIDUAL: 'Individual derived', Module.ADULT: 'Adult questionnaire',
    Module.CHILD: 'Child questionnaire', Module.PROXY: 'Proxy questionnaire',
    Module.ADMIN: 'Administrative', Module.ROSTER: 'Household roster',
    Module.HOUSEHOLD: 'Household derived', Module.HOUSEHOLD_QUESTIONNAIRE: 'Household questionnaire',
    Module.LINK: 'Cross-wave link file',
}
PERSON_MODULES = (Module.INDIVIDUAL, Module.ADULT, Module.CHILD, Module.PROXY, Module.ADMIN, Module.ROSTER)
HOUSEHOLD_MODULES = (Module.HOUSEHOLD, Module.HOUSEHOLD_QUESTIONNAIRE)
OUTCOME_LABELS = {'1':'Interview completed','2':'Refused / not available','3':'Household non-response',
    '4':'Not located','5':'Not tracked','6':'Whole household deceased','7':'Moved outside South Africa',
    '8':'Deceased this wave','9':'Deceased in a prior wave','10':'Not co-resident with continuing sample members'}

# Legacy filter codes as states of the curated concepts they translate to (see `Filters.predicate_filters`).
GENDER_STATES = {'1':'male','2':'female'}
EMPLOYMENT_STATES = {'0':'not_economically_active','1':'unemployed_discouraged','2':'unemployed_strict',
    'unemployed':'unemployed_discouraged,unemployed_strict','3':'employed'}
OUTCOME_STATES = {'1':'interviewed','2':'refused_not_available','3':'household_non_response','4':'not_located',
    '5':'not_tracked','6':'household_deceased','7':'moved_outside_sa','8':'deceased_this_wave',
    '9':'deceased_prior_wave','10':'not_co_resident'}

def optional_number(args: Mapping[str, str], name: str, maximum: int) -> int | None:
    text = args.get(name, '').strip()
    if not text:
        return None
    value = int(text)
    if not 0 <= value <= maximum:
        raise ValueError(f'{name.replace("_", " ")} must be between 0 and {maximum:,}.')
    return value

@dataclass(frozen=True)
class Filters:
    wave: int = 4
    gender: Gender = Gender.ALL
    employment: Employment = Employment.ALL
    outcome: Outcome = Outcome.ALL
    age_min: int | None = None
    age_max: int | None = None
    size_min: int | None = None
    size_max: int | None = None
    income_min: int | None = None
    income_max: int | None = None

    @classmethod
    def parse(cls, args: Mapping[str, str]) -> Filters:
        wave = int(args.get('wave', '4'))
        if wave not in range(1, 5):
            raise ValueError('Choose a wave from 1 to 4.')
        numbers = {name: optional_number(args, name, limit) for name, limit in (
            ('age_min',130),('age_max',130),('size_min',1000),('size_max',1000),
            ('income_min',1_000_000_000),('income_max',1_000_000_000))}
        for low, high in [('age_min','age_max'),('size_min','size_max'),('income_min','income_max')]:
            if numbers[low] is not None and numbers[high] is not None and numbers[low] > numbers[high]:
                raise ValueError('Each minimum must be less than or equal to its maximum.')
        return cls(wave,Gender(args.get('gender','all')),Employment(args.get('employment','all')),
                   Outcome(args.get('outcome','all')),numbers['age_min'],numbers['age_max'],
                   numbers['size_min'],numbers['size_max'],numbers['income_min'],numbers['income_max'])

    def query(self, **changes: str | int | None) -> dict[str, str]:
        result = {name: str(value) for name, value in (
            ('wave',self.wave),('gender',self.gender),('employment',self.employment),
            ('outcome',self.outcome),('age_min',self.age_min),('age_max',self.age_max),
            ('size_min',self.size_min),('size_max',self.size_max),
            ('income_min',self.income_min),('income_max',self.income_max)) if value is not None}
        for name, value in changes.items():
            if value is None:
                result.pop(name, None)
            else:
                result[name] = str(value)
        return result

    def at_wave(self, wave: int) -> Filters:
        return replace(self, wave=wave)

    def predicate_filters(self) -> tuple[str, ...]:
        """These legacy filters as canonical `f=` filters at the view wave, selecting exactly the same people.

        `unknown` and `missing` options select a missing value for any reason; the income maximum is exclusive.
        """
        filters: list[str] = []
        for concept, selected, states in (('gender',self.gender,GENDER_STATES),('employment_status',self.employment,EMPLOYMENT_STATES),
                                          ('interview_outcome',self.outcome,OUTCOME_STATES)):
            if selected.value in ('unknown','missing'):
                filters.append(f'{concept}:missing')
            elif selected.value != 'all':
                filters.append(f'{concept}:{states[selected.value]}')
        for concept, low, high, inclusive in (('age',self.age_min,self.age_max,True),
                                              ('household_residents',self.size_min,self.size_max,True),
                                              ('household_income',self.income_min,self.income_max,False)):
            if low is not None or high is not None:
                upper = '' if high is None else ('' if inclusive else '<')+str(high)
                filters.append(f'{concept}:{"" if low is None else low}..{upper}')
        return tuple(filters)

@dataclass(frozen=True)
class Person:
    pid: int
    age: int | None
    gender: str
    education: str
    employment: str
    hhid: int | None
    outcome: str
    household_size: int | None
    household_income: float | None

@dataclass(frozen=True)
class Relationship:
    pid: int | None
    label: str
    indexed: bool = False

@dataclass(frozen=True)
class Observation:
    wave: int
    person: Person | None
    questionnaire: str
    income_source: str
    mother: Relationship
    father: Relationship

@dataclass(frozen=True)
class HouseholdAssociation:
    wave: int
    hhid: int
    in_roster: bool
    resident: bool | None
    residency: str
    relationship: str
    link_file: bool
    available: bool
    roster_count: int
    resident_count: int

@dataclass(frozen=True)
class HouseholdWave:
    wave: int
    outcome: str
    has_evidence: bool
    households: tuple[HouseholdAssociation, ...]

@dataclass(frozen=True)
class Member:
    pid: int
    residency: str
    relationship: str
    gender: str
    age: int | None
    resident: bool
    partner: Relationship

@dataclass(frozen=True)
class Transition:
    from_wave: int
    from_hhid: int
    to_wave: int
    to_hhid: int
    shared: int
    origin_size: int
    destination_size: int
    people: tuple[int, ...]

@dataclass(frozen=True)
class Variable:
    wave: int
    module: str
    name: str
    source_name: str
    label: str
    source: str
    codes: dict[str, str]

@dataclass(frozen=True)
class Field:
    variable: Variable
    value: str
    raw: str

@dataclass(frozen=True)
class Bar:
    """A chart bar; `filters` are the canonical `f=` filters of its drill-down, the current filters narrowed to it.

    `changes`, the legacy drill-down, is always null now; it stays in the payload until the frontend reads `filters`.
    """
    label: str
    count: int
    filters: tuple[str, ...]
    changes: None = None

@dataclass(frozen=True)
class Chart:
    title: str
    denominator: int
    unit: str
    bars: tuple[Bar, ...]
    missing: int = 0

@dataclass(frozen=True)
class Summary:
    total: int
    interviewed: int
    households: int
    resident_people: int
    charts: tuple[Chart, ...]

def usable_integer(value: Scalar, maximum: int | None = None) -> int | None:
    if value is None or not isinstance(value, (int,float)) or not math.isfinite(value) or value < 0:
        return None
    if maximum is not None and value > maximum:
        return None
    return int(value)

def positive_id(value: Scalar) -> int | None:
    return int(value) if isinstance(value,(int,float)) and math.isfinite(value) and value > 0 else None

def display(value: Scalar, codes: Mapping[str,str] | None = None) -> str:
    if value is None:
        return 'Not recorded'
    key = str(int(value)) if isinstance(value,(int,float)) and float(value).is_integer() else str(value)
    return codes.get(key,key) if codes else key

class Dataset:
    def __init__(self, path: Path = DATABASE, scope_ids: tuple[int, ...] | None = None, cohort_name: str | None = None,
                 selected: tuple[int, ...] | None = None) -> None:
        """`selected` holds the people the filters match (`RulesFacade.matching_people`); None means no filters."""
        self.db = duckdb.connect(str(path), read_only=True)
        self._labels: dict[tuple[int,str,str,bool],dict[str,str]] = {}
        self.scope_ids = scope_ids
        self.cohort_name = cohort_name
        self.selected = selected
        if scope_ids is not None:
            self.db.execute('CREATE TEMP TABLE active_cohort AS SELECT unnest(?::BIGINT[]) pid',[list(scope_ids)])
        if selected is not None:
            self.db.execute('CREATE TEMP TABLE selected_people AS SELECT unnest(?::BIGINT[]) pid',[list(selected)])

    def cohort_where(self, wave: int) -> tuple[str,list[int]]:
        where='p.wave=?'
        if self.selected is not None:
            where+=' AND p.pid IN (SELECT pid FROM selected_people)'
        if self.scope_ids is not None:
            where+=' AND p.pid IN (SELECT pid FROM active_cohort)'
        return where,[wave]

    def peer_values(self, module: Module, column: str, wave: int) -> list[tuple[Scalar, ...]]:
        sql=f'SELECT "{column}" FROM {module.value} WHERE wave=?'
        values=[wave]
        if self.scope_ids is not None:
            if module in HOUSEHOLD_MODULES:
                sql+=' AND hhid IN (SELECT hhid FROM person_wave WHERE wave=? AND pid IN (SELECT pid FROM active_cohort))'
                values.append(wave)
            else:
                sql+=' AND pid IN (SELECT pid FROM active_cohort)'
        return self.db.execute(sql,values).fetchall()

    def __enter__(self) -> Dataset:
        return self

    def __exit__(self, error_type: type[BaseException] | None, error: BaseException | None, traceback: TracebackType | None) -> None:
        self.close()

    def close(self) -> None:
        self.db.close()

    def suggestions(self, kind: LookupKind, prefix: str, wave: int) -> list[Suggestion]:
        if kind==LookupKind.PERSON:
            rows = self.db.execute('''SELECT i.pid,i.waves_with_evidence,p.pid,p.best_age_yrs,p.best_gen_label
                FROM persons i LEFT JOIN person_profile p ON p.pid=i.pid AND p.wave=?
                WHERE starts_with(i.pid::VARCHAR,?)
                ORDER BY CASE WHEN i.pid::VARCHAR=? THEN 0 ELSE 1 END,i.pid LIMIT 8''',[wave,prefix,prefix]).fetchall()
            suggestions: list[Suggestion] = []
            for pid,waves,record_pid,age,gender in rows:
                details = [f'Wave {wave}']
                if record_pid is None:
                    details.append('no wave evidence')
                else:
                    if usable_integer(age,130) is not None:
                        details.append(f'age {int(age)}')
                    if gender:
                        details.append(str(gender))
                details.append(f'{waves} wave'+('s' if waves!=1 else '')+' observed')
                suggestions.append(Suggestion(int(pid),f'Person {pid}',' · '.join(details)))
            return suggestions
        rows = self.db.execute('''SELECT hhid,hhsizer FROM household_wave
            WHERE wave=? AND starts_with(hhid::VARCHAR,?)
            ORDER BY CASE WHEN hhid::VARCHAR=? THEN 0 ELSE 1 END,hhid LIMIT 8''',[wave,prefix,prefix]).fetchall()
        return [Suggestion(int(hhid),f'Household {hhid}',f'Wave {wave} · '+
                (f'{int(size)} derived resident'+('s' if size!=1 else '') if usable_integer(size) is not None else 'resident count not recorded'))
                for hhid,size in rows]

    def labels(self, wave: int, module: str, variable: str, source_name: bool = False) -> dict[str,str]:
        cache_key = (wave,module,variable,source_name)
        if cache_key in self._labels:
            return self._labels[cache_key]
        key = 'source_variable' if source_name else 'variable'
        row = self.db.execute(f'SELECT value_labels FROM variable_dictionary WHERE wave=? AND module=? AND {key}=?', [wave,module,variable]).fetchone()
        self._labels[cache_key] = json.loads(row[0]) if row else {}
        return self._labels[cache_key]

    def outcome_labels(self, wave: int) -> dict[str,str]:
        return {code:OUTCOME_LABELS.get(code,label) for code,label in self.labels(4,'link',f'w{wave}_ind_outcome',True).items()}

    def status(self, wave: int, code: Scalar, has_link: bool, has_admin: bool) -> str:
        if code is not None:
            return display(code,self.outcome_labels(wave))
        return 'Administrative record; outcome not recorded' if has_admin else ('Individual outcome not recorded' if has_link else 'Roster only; no link-file record')

    def relationship(self, wave: int, module: str, variable: str, value: Scalar) -> Relationship:
        codes = self.labels(wave,module,variable)
        key = display(value)
        if key in codes:
            return Relationship(None,codes[key])
        identifier = positive_id(value)
        if identifier is None:
            return Relationship(None,'Not recorded' if value is None else f'Unlabelled code {key}')
        indexed = bool(self.db.execute('SELECT 1 FROM persons WHERE pid=?',[identifier]).fetchone())
        return Relationship(identifier,f'Person {identifier}',indexed)

    def people(self, wave: int, limit: int | None = 40, offset: int = 0, sort: Sort = Sort.PID) -> list[Person]:
        where, values = self.cohort_where(wave)
        sql = f'''SELECT p.pid,p.best_age_yrs,p.best_gen,p.best_edu,p.empl_stat,
            p.hhid,p.ind_outcome,p.has_link_record,p.has_admin_record,h.hhsizer,h.hhincome
            FROM person_wave p LEFT JOIN household_wave h USING(wave,hhid) WHERE {where}'''
        order = {Sort.PID:'p.pid',Sort.AGE:'CASE WHEN p.best_age_yrs BETWEEN 0 AND 130 THEN p.best_age_yrs END DESC NULLS LAST,p.pid',
                 Sort.INCOME:'CASE WHEN h.hhincome>=0 THEN h.hhincome END DESC NULLS LAST,p.pid'}[sort]
        sql += f' ORDER BY {order}'
        if limit is not None:
            sql += ' LIMIT ? OFFSET ?'
            values += [limit,offset]
        rows = self.db.execute(sql,values).fetchall()
        return [self.person_from_row(wave,(row[0],row[1],
            self.profile_label(wave,'best_gen',row[2]),
            self.profile_label(wave,'best_edu',row[3]),
            self.profile_label(wave,'empl_stat',row[4]),*row[5:])) for row in rows]

    def profile_label(self, wave: int, variable: str, value: int | float | None) -> str:
        if value is None:
            return 'Not recorded'
        key = str(int(value))
        return self.labels(wave,'individual_derived',variable).get(key,f'Unlabelled code {key}')

    def person_from_row(self, wave: int, row: tuple[Scalar, ...]) -> Person:
        income = float(row[10]) if isinstance(row[10],(float,int)) and row[10]>=0 else None
        return Person(int(row[0]),usable_integer(row[1],130),str(row[2] or 'Not recorded'),str(row[3] or 'Not recorded'),
                      str(row[4] or 'Not recorded'),positive_id(row[5]),self.status(wave,row[6],bool(row[7]),bool(row[8])),
                      usable_integer(row[9]),income)

    def has_person(self, pid: int) -> bool:
        return self.db.execute('SELECT 1 FROM persons WHERE pid=?',[pid]).fetchone() is not None

    def history(self, pid: int) -> tuple[Observation, ...]:
        if not self.has_person(pid):
            return ()
        observations: list[Observation] = []
        for wave in range(1,5):
            row = self.db.execute('''SELECT p.pid,p.best_age_yrs,p.best_gen_label,p.best_edu_label,p.empl_stat_label,
                p.hhid,p.ind_outcome,p.has_link_record,p.has_admin_record,h.hhsizer,h.hhincome,
                p.questionnaire,h.hhincome_flg,p.best_mthpid,p.best_fthpid
                FROM person_profile p LEFT JOIN household_wave h USING(wave,hhid) WHERE p.wave=? AND p.pid=?''',[wave,pid]).fetchone()
            if row is None:
                observations.append(Observation(wave,None,'Not recorded','Not recorded',Relationship(None,'Not recorded'),Relationship(None,'Not recorded')))
                continue
            mother = self.relationship(wave,'individual_derived','best_mthpid',row[13])
            father = self.relationship(wave,'individual_derived','best_fthpid',row[14])
            observations.append(Observation(wave,self.person_from_row(wave,row[:11]),display(row[11],{'1':'Adult','2':'Child','3':'Proxy'}),
                display(row[12],self.labels(wave,'household_derived','hhincome_flg')),mother,father))
        return tuple(observations)

    def household_history(self, pid: int) -> tuple[HouseholdWave, ...]:
        history=self.history(pid)
        if not history:
            return ()
        rows=self.db.execute('''WITH associations AS (
            SELECT wave,hhid FROM household_membership WHERE pid=?
            UNION SELECT wave,hhid FROM person_wave WHERE pid=? AND has_link_record AND hhid>0
        ), totals AS (
            SELECT m.wave,m.hhid,count(*) roster_count,count(*) FILTER(WHERE r_pres=1) resident_count
            FROM household_membership m JOIN associations a USING(wave,hhid) GROUP BY m.wave,m.hhid
        )
        SELECT a.wave,a.hhid,m.pid,m.r_pres,m.r_relhead,
               coalesce(p.has_link_record AND p.hhid=a.hhid,false),h.hhid,
               coalesce(t.roster_count,0),coalesce(t.resident_count,0)
        FROM associations a
        LEFT JOIN household_membership m ON m.wave=a.wave AND m.hhid=a.hhid AND m.pid=?
        LEFT JOIN person_wave p ON p.wave=a.wave AND p.pid=?
        LEFT JOIN household_wave h ON h.wave=a.wave AND h.hhid=a.hhid
        LEFT JOIN totals t ON t.wave=a.wave AND t.hhid=a.hhid
        ORDER BY a.wave,a.hhid''',[pid,pid,pid,pid]).fetchall()
        associations: list[HouseholdAssociation]=[]
        for wave,hhid,roster_pid,presence,role,linked,available,total,residents in rows:
            in_roster=roster_pid is not None
            resident=(presence==1) if presence in (1,2) else None
            residency=('Resident' if presence==1 else ('Non-resident' if presence==2 else display(presence,self.labels(wave,'household_membership','r_pres')))) if in_roster else 'No roster entry'
            associations.append(HouseholdAssociation(int(wave),int(hhid),in_roster,resident,residency,
                display(role,self.labels(wave,'household_membership','r_relhead')) if in_roster else 'No roster entry',
                bool(linked),available is not None,int(total),int(residents)))
        return tuple(HouseholdWave(observation.wave,observation.person.outcome if observation.person else 'No wave evidence',
            observation.person is not None,tuple(household for household in associations if household.wave==observation.wave))
            for observation in history)

    def memberships(self, pid: int, wave: int | None = None) -> list[tuple[int,int,str,str]]:
        return [(int(r[0]),int(r[1]),str(r[2] or 'Not recorded'),str(r[3] or 'Not recorded')) for r in self.db.execute(
            'SELECT wave,hhid,r_pres_label,r_relhead_label FROM membership_profile WHERE pid=?'+(' AND wave=?' if wave else '')+' ORDER BY wave,hhid',
            [pid,wave] if wave else [pid]).fetchall()]

    def members(self, wave: int, hhid: int, resident_only: bool = False) -> list[Member]:
        rows = self.db.execute('''SELECT m.pid,m.r_pres_label,m.r_relhead_label,m.r_gen_label,p.best_age_yrs,m.r_pres,m.r_parhpid
            FROM membership_profile m LEFT JOIN person_wave p USING(wave,pid) WHERE m.wave=? AND m.hhid=?'''+
            (' AND m.r_pres=1' if resident_only else '')+' ORDER BY CASE WHEN m.r_pres=1 THEN 0 ELSE 1 END,m.pid',[wave,hhid]).fetchall()
        return [Member(int(r[0]),str(r[1] or 'Not recorded'),str(r[2] or 'Not recorded'),str(r[3] or 'Not recorded'),
                       usable_integer(r[4],130),r[5]==1,self.relationship(wave,'household_membership','r_parhpid',r[6])) for r in rows]

    def household(self, wave: int, hhid: int) -> tuple[int | None,float | None,str] | None:
        row = self.db.execute('SELECT hhsizer,hhincome,hhincome_flg FROM household_wave WHERE wave=? AND hhid=?',[wave,hhid]).fetchone()
        if not row:
            return None
        return usable_integer(row[0]),float(row[1]) if row[1] is not None and row[1]>=0 else None,display(row[2],self.labels(wave,'household_derived','hhincome_flg'))

    def transitions(self, wave: int, hhid: int) -> list[Transition]:
        rows = self.db.execute('''SELECT t.from_wave,t.from_hhid,t.to_wave,t.to_hhid,t.shared_residents,t.from_residents,t.to_residents,
            list(a.pid ORDER BY a.pid) FROM household_transitions t
            JOIN household_membership a ON a.wave=t.from_wave AND a.hhid=t.from_hhid AND a.r_pres=1
            JOIN household_membership b ON b.wave=t.to_wave AND b.hhid=t.to_hhid AND b.pid=a.pid AND b.r_pres=1
            WHERE (t.from_wave=? AND t.from_hhid=?) OR (t.to_wave=? AND t.to_hhid=?)
            GROUP BY ALL ORDER BY t.from_wave,t.shared_residents DESC,t.from_hhid,t.to_hhid''',[wave,hhid,wave,hhid]).fetchall()
        return [Transition(*(int(v) for v in r[:7]),tuple(int(pid) for pid in r[7])) for r in rows]

    def variables(self, search: str, wave: int | None, module: Module | None, limit: int = 60, offset: int = 0) -> tuple[int,list[Variable]]:
        clauses = ["(source_variable ILIKE ? OR label ILIKE ? OR value_labels ILIKE ?)"]
        values: list[str | int] = [f'%{search}%',f'%{search}%',f'%{search}%']
        if wave:
            clauses.append('wave=?'); values.append(wave)
        if module:
            clauses.append('module=?'); values.append(module.value)
        where = ' AND '.join(clauses)
        total = int(self.db.execute(f'SELECT count(*) FROM variable_dictionary WHERE {where}',values).fetchone()[0])
        rows = self.db.execute(f'''SELECT wave,module,variable,source_variable,label,source_file,value_labels
            FROM variable_dictionary WHERE {where} ORDER BY module,source_variable,wave LIMIT ? OFFSET ?''',values+[limit,offset]).fetchall()
        return total,[Variable(int(r[0]),str(r[1]),str(r[2]),str(r[3]),str(r[4]),str(r[5]),json.loads(r[6])) for r in rows]

    def fields(self, wave: int, identifier: int, module: Module, search: str = '', roster_hhid: int | None = None) -> tuple[bool,list[Field]]:
        key = 'hhid' if module in HOUSEHOLD_MODULES else 'pid'
        criteria = f'wave=? AND {key}=?'
        values = [wave,identifier]
        if module==Module.ROSTER:
            if roster_hhid is None:
                raise ValueError('Roster source fields require a specific household ID.')
            criteria += ' AND hhid=?'
            values.append(roster_hhid)
        exists = bool(self.db.execute(f'SELECT 1 FROM {module.value} WHERE {criteria}',values).fetchone())
        _, variables = self.variables(search,wave,module,limit=2000)
        columns = [v.name for v in variables if v.name not in ('hhid','pid')]
        if not exists or not columns:
            return exists,[]
        selected = ','.join('"'+name.replace('"','""')+'"' for name in columns)
        row = self.db.execute(f'SELECT {selected} FROM {module.value} WHERE {criteria}',values).fetchone()
        return True,[Field(v,display(value,v.codes),display(value)) for v,value in zip((v for v in variables if v.name not in ('hhid','pid')),row,strict=True)]

    def summary(self, wave: int, filters: tuple[str, ...]) -> Summary:
        """Charts of the selected people in `wave`; `filters` are the canonical `f=` filters that selected them."""
        def drill(condition: str) -> tuple[str, ...]:
            return filters if condition in filters else (*filters,condition)
        def bucket(concept: str, low: int, high: int | None) -> tuple[str, ...]:
            return drill(f'{concept}:{low}..'+('' if high is None else f'<{high}'))
        where,values = self.cohort_where(wave)
        base = f'FROM person_wave p LEFT JOIN household_wave h USING(wave,hhid) WHERE {where}'
        age_ranges = [(0,14),(15,24),(25,34),(35,44),(45,54),(55,64),(65,130)]
        age_counts = ','.join(f'count(*) FILTER(WHERE p.best_age_yrs BETWEEN {low} AND {high})' for low,high in age_ranges)
        total,interviewed,households,residents,*ages = self.db.execute(f'''SELECT count(*),count(*) FILTER(WHERE ind_outcome=1),
            count(DISTINCT p.hhid),count(*) FILTER(WHERE EXISTS(SELECT 1 FROM household_membership m WHERE m.wave=p.wave AND m.pid=p.pid AND m.r_pres=1)),
            {age_counts} {base}''',values).fetchone()
        age_bars = tuple(Bar(f'{low}–{high}' if high<130 else '65+',int(count),bucket('age',low,high+1 if high<130 else None))
                         for (low,high),count in zip(age_ranges,ages,strict=True))
        charts = [Chart('Age',int(total),'people',age_bars,int(total)-sum(b.count for b in age_bars))]
        for title,column,codes,concept,states in [('Gender','best_gen',[1,2],'gender',GENDER_STATES),
                                                  ('Employment','empl_stat',[0,1,2,3],'employment_status',EMPLOYMENT_STATES)]:
            rows = self.db.execute(f'SELECT p.{column},count(*) {base} AND p.{column} IN ({",".join(str(c) for c in codes)}) GROUP BY p.{column} ORDER BY p.{column}',values).fetchall()
            bars = tuple(Bar(self.profile_label(wave,column,r[0]),int(r[1]),drill(f'{concept}:{states[str(int(r[0]))]}')) for r in rows)
            charts.append(Chart(title,int(total),'people',bars,int(total)-sum(b.count for b in bars)))
        outcome_rows = self.db.execute(f'SELECT p.ind_outcome,count(*) {base} GROUP BY p.ind_outcome ORDER BY p.ind_outcome NULLS LAST',values).fetchall()
        outcome_codes = self.outcome_labels(wave)
        charts.append(Chart('Interview outcome',int(total),'people',tuple(Bar(display(r[0],outcome_codes),int(r[1]),
            drill('interview_outcome:'+(OUTCOME_STATES[str(int(r[0]))] if r[0] is not None else 'missing'))) for r in outcome_rows)))
        household_base = f'FROM (SELECT DISTINCT h.wave,h.hhid,h.hhsizer,h.hhincome {base} AND h.hhid IS NOT NULL) selected'
        size_ranges = [(1,1),(2,2),(3,4),(5,6),(7,1000)]
        income_ranges = [(0,2000),(2000,5000),(5000,10000),(10000,20000),(20000,None)]
        household_counts = ','.join(
            [f'count(*) FILTER(WHERE hhsizer BETWEEN {low} AND {high})' for low,high in size_ranges] +
            [f'count(*) FILTER(WHERE hhincome>={low}'+(f' AND hhincome<{high}' if high is not None else '')+')' for low,high in income_ranges])
        counts = self.db.execute(f'SELECT {household_counts} {household_base}',values).fetchone()
        size_bars = tuple(Bar(str(low) if low==high else (f'{low}–{high}' if high<1000 else '7+'),int(count),
                              bucket('household_residents',low,high+1 if high<1000 else None))
                          for (low,high),count in zip(size_ranges,counts[:len(size_ranges)],strict=True))
        charts.append(Chart('Household resident count',int(households),'linked households',size_bars,int(households)-sum(b.count for b in size_bars)))
        income_bars = tuple(Bar(f'R{low:,}–<{high:,}' if high else f'R{low:,}+',int(count),bucket('household_income',low,high))
                           for (low,high),count in zip(income_ranges,counts[len(size_ranges):],strict=True))
        charts.append(Chart('Monthly household income',int(households),'linked households',income_bars,int(households)-sum(b.count for b in income_bars)))
        return Summary(int(total),int(interviewed),int(households),int(residents),tuple(charts))

    def coverage(self) -> list[tuple[int,int,int]]:
        return [(int(r[0]),int(r[1]),int(r[2])) for r in self.db.execute('SELECT wave,count(*),count(*) FILTER(WHERE ind_outcome=1) FROM person_wave GROUP BY wave ORDER BY wave').fetchall()]
