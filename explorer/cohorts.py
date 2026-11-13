"""Follow the same baseline PIDs across every wave without reselecting members."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum

from .data import Dataset, Filters, Scalar, usable_integer, positive_id

class EmploymentState(StrEnum):
    EMPLOYED = 'employed'
    UNEMPLOYED = 'unemployed'
    INACTIVE = 'inactive'
    DECEASED = 'deceased'
    NOT_RECORDED = 'not_recorded'
    NO_EVIDENCE = 'no_evidence'

STATE_LABELS: dict[EmploymentState,str] = {
    EmploymentState.EMPLOYED:'Employed',
    EmploymentState.UNEMPLOYED:'Unemployed (strict + discouraged)',
    EmploymentState.INACTIVE:'Not economically active',
    EmploymentState.DECEASED:'Recorded deceased',
    EmploymentState.NOT_RECORDED:'Employment not recorded',
    EmploymentState.NO_EVIDENCE:'No wave evidence',
}

@dataclass(frozen=True)
class CohortObservation:
    pid: int
    wave: int
    state: EmploymentState
    employment_code: int | None
    employment_label: str
    outcome_code: int | None
    outcome: str
    hhid: int | None
    age: int | None
    gender: str

@dataclass(frozen=True)
class StateCount:
    state: EmploymentState
    count: int
    percent: float

@dataclass(frozen=True)
class OutcomeCount:
    label: str
    count: int

@dataclass(frozen=True)
class WaveSnapshot:
    wave: int
    states: tuple[StateCount, ...]
    strict_unemployed: int
    discouraged: int
    missing_reasons: tuple[OutcomeCount, ...]

    def count(self, state: EmploymentState) -> int:
        return next(item.count for item in self.states if item.state==state)

    @property
    def employment_observed(self) -> int:
        return sum(self.count(state) for state in (EmploymentState.EMPLOYED,EmploymentState.UNEMPLOYED,EmploymentState.INACTIVE))

@dataclass(frozen=True)
class CohortHistory:
    baseline_wave: int
    size: int
    snapshots: tuple[WaveSnapshot, ...]
    observations: tuple[CohortObservation, ...]

    def people(self, wave: int, state: EmploymentState | None = None) -> tuple[CohortObservation, ...]:
        return tuple(row for row in self.observations if row.wave==wave and (state is None or row.state==state))

@dataclass(frozen=True)
class PersonPath:
    pid: int
    states: tuple[EmploymentState, ...]

@dataclass(frozen=True)
class TransitionCount:
    from_wave: int
    to_wave: int
    source: EmploymentState
    target: EmploymentState
    count: int

@dataclass(frozen=True)
class Trajectories:
    waves: tuple[int, ...]
    states: tuple[EmploymentState, ...]
    people: tuple[PersonPath, ...]
    transitions: tuple[TransitionCount, ...]

def trajectories(history: CohortHistory) -> Trajectories:
    waves = tuple(snapshot.wave for snapshot in history.snapshots)
    paths: dict[int,list[EmploymentState]] = {}
    for observation in history.observations:
        paths.setdefault(observation.pid,[]).append(observation.state)
    people = tuple(PersonPath(pid,tuple(states)) for pid,states in sorted(paths.items()))
    counts: Counter[tuple[int,int,EmploymentState,EmploymentState]] = Counter()
    for person in people:
        for index in range(len(waves)-1):
            counts[(waves[index],waves[index+1],person.states[index],person.states[index+1])] += 1
    links = tuple(TransitionCount(start,end,source,target,count) for (start,end,source,target),count in sorted(counts.items()))
    return Trajectories(waves,tuple(EmploymentState),people,links)

def employment_state(observed: bool, employment_code: int | None, outcome_code: int | None) -> EmploymentState:
    if not observed:
        return EmploymentState.NO_EVIDENCE
    if outcome_code in (6,8,9):
        return EmploymentState.DECEASED
    if employment_code==3:
        return EmploymentState.EMPLOYED
    if employment_code in (1,2):
        return EmploymentState.UNEMPLOYED
    if employment_code==0:
        return EmploymentState.INACTIVE
    return EmploymentState.NOT_RECORDED

def source_code(value: Scalar) -> int | None:
    return int(value) if isinstance(value,(float,int)) else None

def cohort_history(data: Dataset, baseline_wave: int) -> CohortHistory:
    """Follow the baseline across waves: the active saved cohort if there is one, else the people `data` selects
    (everyone with a record in `baseline_wave` when nothing is selected)."""
    where,values = data.cohort_where(baseline_wave)
    baseline_sql=f'SELECT p.pid FROM person_profile p WHERE {where}'
    if data.scope_ids is not None:
        baseline_sql='SELECT pid FROM active_cohort'
        values=[]
    rows = data.db.execute(f'''WITH baseline AS ({baseline_sql})
    SELECT b.pid,w.wave,p.pid,p.empl_stat,p.empl_stat_label,p.ind_outcome,p.has_link_record,
           p.has_admin_record,p.hhid,p.best_age_yrs,p.best_gen_label
    FROM baseline b CROSS JOIN range(1,5) w(wave)
    LEFT JOIN person_profile p ON p.pid=b.pid AND p.wave=w.wave
    ORDER BY w.wave,b.pid''',values).fetchall()
    observations: list[CohortObservation] = []
    for pid,wave,observed_pid,work,work_label,outcome,has_link,has_admin,hhid,age,gender in rows:
        code,outcome_code = source_code(work),source_code(outcome)
        state = employment_state(observed_pid is not None,code,outcome_code)
        interview = data.status(wave,outcome,bool(has_link),bool(has_admin)) if observed_pid is not None else 'No wave evidence'
        observations.append(CohortObservation(int(pid),int(wave),state,code,str(work_label or 'Not recorded'),
                            outcome_code,interview,positive_id(hhid),usable_integer(age,130),str(gender or 'Not recorded')))
    size = sum(row.wave==baseline_wave for row in observations)
    snapshots: list[WaveSnapshot] = []
    for wave in range(1,5):
        records = [row for row in observations if row.wave==wave]
        counts = Counter(row.state for row in records)
        missing = Counter(row.outcome for row in records if row.state==EmploymentState.NOT_RECORDED)
        snapshots.append(WaveSnapshot(wave,tuple(StateCount(state,counts[state],100*counts[state]/size if size else 0) for state in EmploymentState),
                                      sum(row.employment_code==2 and row.state==EmploymentState.UNEMPLOYED for row in records),
                                      sum(row.employment_code==1 and row.state==EmploymentState.UNEMPLOYED for row in records),
                                      tuple(OutcomeCount(label,count) for label,count in missing.most_common())))
    return CohortHistory(baseline_wave,size,tuple(snapshots),tuple(observations))

def baseline_description(filters: Filters, outcome_labels: dict[str,str], extra: tuple[str, ...] = ()) -> tuple[str, ...]:
    """The legacy filters in words, followed by `extra`, the `f=` filters that are not legacy filters."""
    conditions: list[str] = []
    gender_labels = {'1':'Male','2':'Female','unknown':'Gender other / missing'}
    employment_labels = {'0':'Not economically active','1':'Unemployed: discouraged','2':'Unemployed: strict','unemployed':'Unemployed: strict + discouraged','3':'Employed','unknown':'Employment other / missing'}
    if filters.gender.value!='all':
        conditions.append(gender_labels[filters.gender.value])
    if filters.employment.value!='all':
        conditions.append(employment_labels[filters.employment.value])
    if filters.outcome.value!='all':
        conditions.append(outcome_labels.get(filters.outcome.value,'No recorded individual outcome'))
    for label,low,high in [('Age',filters.age_min,filters.age_max),('Household residents',filters.size_min,filters.size_max)]:
        if low is not None:
            conditions.append(f'{label} ≥ {low}')
        if high is not None:
            conditions.append(f'{label} ≤ {high}')
    if filters.income_min is not None:
        conditions.append(f'Household income ≥ R{filters.income_min:,}')
    if filters.income_max is not None:
        conditions.append(f'Household income < R{filters.income_max:,}')
    return (*conditions,*extra) or ('All people with baseline-wave evidence',)
