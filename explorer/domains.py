"""Curated person domains and explicit same-wave, unweighted comparison groups."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
import json
import math
from statistics import median

from .data import Dataset, Module, Scalar, Variable, display

class Domain(StrEnum):
    EDUCATION = 'education'
    FAMILY = 'family'
    WORK = 'work'
    FINANCES = 'finances'
    HEALTH = 'health'
    HOUSING = 'housing'

class Measure(StrEnum):
    CATEGORY = 'category'
    NUMBER = 'number'
    MONEY = 'money'

@dataclass(frozen=True)
class Source:
    module: Module
    column: str

@dataclass(frozen=True)
class Indicator:
    title: str
    sources: tuple[Source, ...]
    measure: Measure = Measure.CATEGORY
    unit: str = ''
    minimum: float | None = None
    maximum: float | None = None
    note: str = ''

@dataclass(frozen=True)
class DomainDefinition:
    title: str
    description: str
    indicators: tuple[Indicator, ...]

DOMAINS: dict[Domain,DomainDefinition] = {
    Domain.EDUCATION: DomainDefinition('Education','Qualifications and completed study.',(
        Indicator('Highest education',(Source(Module.INDIVIDUAL,'best_edu'),),note='Source qualifications are categories, not years of schooling.'),
        Indicator('Completed tertiary study',(Source(Module.ADULT,'a_edter'),)),
    )),
    Domain.FAMILY: DomainDefinition('Family and household','Relationships and the household around this person.',(
        Indicator('Household residents',(Source(Module.HOUSEHOLD,'hhsizer'),),Measure.NUMBER,'residents',minimum=0),
        Indicator('Marital status',(Source(Module.INDIVIDUAL,'best_marstt'),Source(Module.ADULT,'a_marstt'))),
    )),
    Domain.WORK: DomainDefinition('Work','Employment, working time and earnings.',(
        Indicator('Employment status',(Source(Module.INDIVIDUAL,'empl_stat'),)),
        Indicator('Weekly work hours',(Source(Module.ADULT,'a_em1hrs'),),Measure.NUMBER,'hours / week',minimum=0,maximum=168,note='Primary occupation; usable reported hours only.'),
        Indicator('Monthly job take-home pay',(Source(Module.INDIVIDUAL,'fwag'),),Measure.MONEY,'per month',minimum=0,note='Primary and secondary jobs. Missing or inapplicable pay is not zero.'),
    )),
    Domain.FINANCES: DomainDefinition('Finances','Household resources and the individual balance sheet.',(
        Indicator('Monthly household income',(Source(Module.HOUSEHOLD,'hhincome'),),Measure.MONEY,'per month',minimum=0,note='Nominal monthly rand, full imputations.'),
        Indicator('Monthly household spending',(Source(Module.HOUSEHOLD,'expenditure'),),Measure.MONEY,'per month',minimum=0,note='Nominal monthly rand, with imputations.'),
        Indicator('Individual net worth',(Source(Module.INDIVIDUAL,'pi_net_worth_i'),),Measure.MONEY,note='Pre-imputation net worth. Genuine negative balances are included; source-labelled missing codes are excluded.'),
    )),
    Domain.HEALTH: DomainDefinition('Health and wellbeing','Reported health, a recorded measurement and life satisfaction.',(
        Indicator('Perceived health',(Source(Module.ADULT,'a_hldes'),Source(Module.CHILD,'c_hldes'))),
        Indicator('Systolic blood pressure',(Source(Module.ADULT,'a_bpsys_1'),),Measure.NUMBER,'mmHg',minimum=1,note='First recorded reading. Sample position is not a clinical assessment.'),
        Indicator('Life satisfaction',(Source(Module.ADULT,'a_wbsat'),),Measure.NUMBER,'on the source scale',minimum=1,maximum=10),
    )),
    Domain.HOUSING: DomainDefinition('Housing and services','Space, electricity and the household water supply.',(
        Indicator('Rooms in the household',(Source(Module.HOUSEHOLD_QUESTIONNAIRE,'h_dwlrms'),),Measure.NUMBER,'rooms',minimum=0),
        Indicator('Electricity access',(Source(Module.HOUSEHOLD_QUESTIONNAIRE,'h_enrgelec'),)),
        Indicator('Main water source',(Source(Module.HOUSEHOLD_QUESTIONNAIRE,'h_watsrc'),)),
    )),
}

@dataclass(frozen=True)
class NumericContext:
    count: int
    percentile: float | None
    below: int
    equal: int
    above: int
    median: float | None

@dataclass(frozen=True)
class CategoryBar:
    label: str
    count: int
    percent: float
    current: bool

@dataclass(frozen=True)
class IndicatorCard:
    indicator: Indicator
    variable: Variable | None
    value: str
    raw: str
    available: bool
    population: str
    total: int
    excluded: int
    numeric: NumericContext | None = None
    categories: tuple[CategoryBar, ...] = ()
    same_percent: float | None = None
    median_display: str = ''
    explanation: str = ''

def numeric_context(values: list[float], current: float | None) -> NumericContext:
    """Midrank percentile: 100 * (strictly below + half of ties) / usable N."""
    ordered = sorted(values)
    count = len(ordered)
    if not count:
        return NumericContext(0,None,0,0,0,None)
    if current is None:
        return NumericContext(count,None,0,0,0,median(ordered))
    below = bisect_left(ordered,current)
    equal = bisect_right(ordered,current)-below
    return NumericContext(count,100*(below+equal/2)/count,below,equal,count-below-equal,median(ordered))

def missing_label(label: str) -> bool:
    folded = label.casefold().replace('’',"'")
    return any(word in folded for word in ('missing','refus',"don't know",'not applicable','not asked','dead: no data'))

def numeric_value(value: Scalar) -> float | None:
    return float(value) if isinstance(value,(int,float)) and math.isfinite(value) else None

def format_number(value: float | None, measure: Measure) -> str:
    if value is None:
        return 'Not recorded'
    if measure==Measure.MONEY:
        return f'R{value:,.2f}' if value>=0 else f'−R{abs(value):,.2f}'
    return f'{value:,.0f}' if value.is_integer() else f'{value:,.2f}'

def category_bars(counts: Counter[float], codes: dict[str,str], current: float | None) -> tuple[CategoryBar, ...]:
    total = sum(counts.values())
    selected = [value for value,_ in counts.most_common(4)]
    if current is not None and current in counts and current not in selected:
        selected.append(current)
    bars = [CategoryBar(display(value,codes),counts[value],100*counts[value]/total,value==current) for value in selected]
    other = total-sum(bar.count for bar in bars)
    if other:
        bars.append(CategoryBar('Other responses',other,100*other/total,False))
    return tuple(bars)

def source_variable(data: Dataset, wave: int, source: Source) -> Variable | None:
    row = data.db.execute('''SELECT source_variable,label,source_file,value_labels FROM variable_dictionary
        WHERE wave=? AND module=? AND variable=?''',[wave,source.module.value,source.column]).fetchone()
    return Variable(wave,source.module.value,source.column,str(row[0]),str(row[1]),str(row[2]),json.loads(row[3])) if row else None

def household_module(module: Module) -> bool:
    return module in (Module.HOUSEHOLD,Module.HOUSEHOLD_QUESTIONNAIRE)

def comparison_population(module: Module, wave: int) -> str:
    names = {Module.HOUSEHOLD:'households',Module.HOUSEHOLD_QUESTIONNAIRE:'household questionnaire records',
             Module.ADULT:'adult questionnaire respondents',Module.CHILD:'child questionnaire respondents',
             Module.INDIVIDUAL:'individual-derived records'}
    return f'Wave {wave} · {names[module]} with usable values'

def indicator_card(data: Dataset, pid: int, wave: int, hhid: int | None, indicator: Indicator) -> IndicatorCard:
    # Pick a source actually containing this person (adult versus child, or release-specific alternatives).
    available_sources: list[tuple[Source,Variable]] = []
    selected: tuple[Source,Variable,Scalar] | None = None
    for source in indicator.sources:
        variable = source_variable(data,wave,source)
        if variable is None:
            continue
        available_sources.append((source,variable))
        identifier = hhid if household_module(source.module) else pid
        key = 'hhid' if household_module(source.module) else 'pid'
        row = data.db.execute(f'SELECT "{source.column}" FROM {source.module.value} WHERE wave=? AND {key}=?',[wave,identifier]).fetchone()
        if row is not None:
            selected = source,variable,row[0]
            break
    if not available_sources:
        return IndicatorCard(indicator,None,f'Not collected in wave {wave}','',False,'',0,0,
                             explanation='This indicator is absent from the downloaded release for this wave.')
    if selected is None:
        source,variable = available_sources[0]
        raw: Scalar = None
        explanation = 'No unambiguous household selected.' if household_module(source.module) and hhid is None else 'No record in this source module for this person and wave.'
    else:
        source,variable,raw = selected
        explanation = ''
    codes = variable.codes
    excluded_codes = {float(code) for code,label in codes.items() if missing_label(label)}
    category_codes = {float(code) for code,label in codes.items() if not missing_label(label) and float(code)>=0}

    def usable(value: Scalar) -> float | None:
        number = numeric_value(value)
        if number is None or number in excluded_codes:
            return None
        if indicator.measure==Measure.CATEGORY:
            return number if number in category_codes else None
        if indicator.minimum is not None and number<indicator.minimum:
            return None
        if indicator.maximum is not None and number>indicator.maximum:
            return None
        return number

    rows = data.peer_values(source.module,source.column,wave)
    values = [number for row in rows if (number:=usable(row[0])) is not None]
    current = usable(raw) if selected is not None else None
    population = comparison_population(source.module,wave)
    if data.cohort_name:
        population = f'Saved cohort “{data.cohort_name}” · '+population
    excluded = len(rows)-len(values)
    if current is None and not explanation:
        explanation = 'The current value is missing, inapplicable or outside this indicator’s usable source values. It is not ranked.'
    shown = display(raw,codes) if indicator.measure==Measure.CATEGORY or current is None else format_number(current,indicator.measure)
    if selected is None:
        shown = 'No household selected' if household_module(source.module) and hhid is None else 'No source record'
    if indicator.measure==Measure.CATEGORY:
        counts = Counter(values)
        same = 100*counts[current]/len(values) if current is not None and values else None
        return IndicatorCard(indicator,variable,shown,display(raw),current is not None,population,len(rows),excluded,
                             categories=category_bars(counts,codes,current),same_percent=same,explanation=explanation)
    comparison = numeric_context(values,current)
    return IndicatorCard(indicator,variable,shown,display(raw),current is not None,population,len(rows),excluded,
                         numeric=comparison,median_display=format_number(comparison.median,indicator.measure),explanation=explanation)

def domain_cards(data: Dataset, pid: int, wave: int, hhid: int | None, domain: Domain) -> tuple[IndicatorCard, ...]:
    return tuple(indicator_card(data,pid,wave,hhid,indicator) for indicator in DOMAINS[domain].indicators)
