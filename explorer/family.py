"""Household family diagrams from same-wave PID links and explicit roster roles."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import json
from html import escape
import subprocess
import xml.etree.ElementTree as ET

from .data import Dataset, Relationship, Scalar, display, usable_integer


class LinkKind(StrEnum):
    MOTHER = 'mother'
    FATHER = 'father'
    MARRIED = 'married'
    COHABITING = 'cohabiting'
    PARTNER = 'partner'
    HEAD = 'head'


class Marriage(StrEnum):
    MARRIED = 'married'
    COHABITING = 'cohabiting'
    OTHER = 'other'
    UNKNOWN = 'unknown'


@dataclass(frozen=True)
class FamilyNode:
    pid: int
    age: int | None
    gender: str
    residency: str
    head_role: str
    marital_status: str
    in_roster: bool
    in_selection: bool
    indexed: bool


@dataclass(frozen=True)
class Reading:
    person: int
    field: str
    raw: str
    relationship: Relationship


@dataclass(frozen=True)
class FamilyLink:
    source: int
    target: int
    kind: LinkKind
    label: str
    evidence: tuple[Reading, ...]
    generations: int | None = 1


@dataclass(frozen=True)
class FamilyGraph:
    nodes: tuple[FamilyNode, ...]
    links: tuple[FamilyLink, ...]
    readings: tuple[Reading, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class FamilyMember:
    node: FamilyNode
    mother: tuple[Reading, ...]
    father: tuple[Reading, ...]
    partner: Reading
    marriage: Marriage
    marital_reading: Reading
    head_code: int | None


def code(value: Scalar) -> int | None:
    return int(value) if isinstance(value,(int,float)) else None


def household_family(data: Dataset, wave: int, hhid: int, residents_only: bool = True) -> FamilyGraph:
    rows=data.db.execute('''SELECT m.pid,m.r_pres,m.r_relhead,m.r_gen,p.best_age_yrs,
        m.r_mthpid,m.r_fthpid,m.r_parhpid,m.r_marstt,m.r_mar,
        p.best_mthpid,p.best_fthpid,p.best_marstt
        FROM household_membership m LEFT JOIN person_wave p USING(wave,pid)
        WHERE m.wave=? AND m.hhid=? ORDER BY m.pid''',[wave,hhid]).fetchall()

    def reading(pid: int, module: str, field: str, value: Scalar) -> Reading:
        return Reading(pid,module+'.'+field,display(value),data.relationship(wave,module,field,value))

    records: dict[int,FamilyMember]={}
    for row in rows:
        pid=int(row[0])
        # Wave 4 replaced r_marstt with r_mar; the derived status is a fallback.
        marital_field='r_mar' if wave==4 else 'r_marstt'
        marital_raw=row[9] if wave==4 else row[8]
        marital_code=code(marital_raw)
        if marital_code is not None and marital_code>0:
            marital_source='household_membership.'+marital_field
            marital_label=display(marital_raw,data.labels(wave,'household_membership',marital_field))
            marriage=Marriage.MARRIED if marital_code==1 else (Marriage.COHABITING if marital_code==2 else (Marriage.UNKNOWN if wave==4 else Marriage.OTHER))
        else:
            marital_source='individual_derived.best_marstt'
            marital_raw=row[12]
            marital_code=code(row[12])
            marital_label=display(row[12],data.labels(wave,'individual_derived','best_marstt'))
            marriage=Marriage.MARRIED if marital_code==1 else (Marriage.COHABITING if marital_code==2 else (Marriage.OTHER if marital_code in (3,4,5) else Marriage.UNKNOWN))
        node=FamilyNode(pid,usable_integer(row[4],130),display(row[3],data.labels(wave,'household_membership','r_gen')),
            'Resident' if row[1]==1 else 'Roster: '+display(row[1],data.labels(wave,'household_membership','r_pres')),
            display(row[2],data.labels(wave,'household_membership','r_relhead')),marital_label,True,
            row[1]==1 or not residents_only,True)
        records[pid]=FamilyMember(node,
            (reading(pid,'individual_derived','best_mthpid',row[10]),reading(pid,'household_membership','r_mthpid',row[5])),
            (reading(pid,'individual_derived','best_fthpid',row[11]),reading(pid,'household_membership','r_fthpid',row[6])),
            reading(pid,'household_membership','r_parhpid',row[7]),marriage,
            Reading(pid,marital_source,display(marital_raw),Relationship(None,marital_label)),code(row[2]))

    nodes={pid:member.node for pid,member in records.items() if member.node.in_selection}
    readings: list[Reading]=[]
    notes: list[str]=[]
    links: dict[tuple[int,int,LinkKind],list[Reading]]={}
    partners: dict[tuple[int,int],list[Reading]]={}

    def include(pid: int, indexed: bool = True) -> None:
        if pid not in nodes:
            nodes[pid]=records[pid].node if pid in records else FamilyNode(pid,None,'Not recorded',
                'Outside this household roster','Linked relative','Not recorded',False,False,indexed)

    for member in records.values():
        if not member.node.in_selection:
            continue
        pid=member.node.pid
        for kind,claims in ((LinkKind.MOTHER,member.mother),(LinkKind.FATHER,member.father)):
            readings.extend(claims)
            targets={claim.relationship.pid for claim in claims if claim.relationship.pid is not None}
            if len(targets)>1:
                notes.append(f'Person {pid} has different {kind.value} IDs in the roster and derived file; both recorded links are shown.')
            for claim in claims:
                parent=claim.relationship.pid
                if parent is None:
                    continue
                if parent==pid:
                    notes.append(f'Person {pid} is recorded as their own {kind.value}; this self-link is omitted.')
                    continue
                include(parent,claim.relationship.indexed)
                links.setdefault((parent,pid,kind),[]).append(claim)
        claim=member.partner
        readings.append(claim)
        partner=claim.relationship.pid
        if partner is not None:
            if partner==pid:
                notes.append(f'Person {pid} is recorded as their own partner; this self-link is omitted.')
            else:
                include(partner,claim.relationship.indexed)
                pair=(min(pid,partner),max(pid,partner))
                partners.setdefault(pair,[]).append(claim)

    edges=[FamilyLink(parent,child,kind,kind.value.title(),tuple(evidence)) for (parent,child,kind),evidence in links.items()]
    for (first,second),evidence in partners.items():
        statuses={records[pid].marriage for pid in (first,second) if pid in records}-{Marriage.UNKNOWN}
        if statuses=={Marriage.MARRIED}:
            kind,label=LinkKind.MARRIED,'Married'
        elif statuses=={Marriage.COHABITING}:
            kind,label=LinkKind.COHABITING,'Living together'
        else:
            kind,label=LinkKind.PARTNER,'Spouse / partner'
            if len(statuses)>1:
                notes.append(f'People {first} and {second} have differing marital statuses; their partner link is shown without classifying it as marriage.')
        # Retain status evidence alongside the PID claim, not just a derived label.
        status_evidence=list(evidence)
        for pid in (first,second):
            if pid in records:
                record=records[pid]
                status_evidence.append(record.marital_reading)
        edges.append(FamilyLink(first,second,kind,label,tuple(status_evidence),0))

    # Roster roles help connect otherwise isolated relatives (e.g. grandchildren
    # whose parents' IDs are absent). They are always dotted, explicitly labelled.
    heads=[member for member in records.values() if member.head_code==1]
    if len(heads)==1:
        head=heads[0].node.pid
        adjacency: dict[int,set[int]]={pid:set() for pid in nodes}
        for edge in edges:
            adjacency.setdefault(edge.source,set()).add(edge.target)
            adjacency.setdefault(edge.target,set()).add(edge.source)

        def connected_to_head() -> set[int]:
            found={head};pending=[head]
            while pending:
                for neighbor in adjacency.get(pending.pop(),set())-found:
                    found.add(neighbor);pending.append(neighbor)
            return found

        for member in records.values():
            pid=member.node.pid
            if not member.node.in_selection or member.head_code is None or member.head_code<=0:
                continue
            if member.head_code not in range(3,31):
                continue
            if member.head_code in (3,30):
                if any(edge.kind in (LinkKind.MARRIED,LinkKind.COHABITING,LinkKind.PARTNER) and {edge.source,edge.target}=={head,pid} for edge in edges):
                    continue
                if any(records[person].partner.relationship.pid not in (None,other) for person,other in ((pid,head),(head,pid))):
                    notes.append(f'Person {pid} is reported as a spouse/partner of head {head}, while partner-ID fields point to other people; the dotted head relationship is retained separately.')
            elif pid in connected_to_head():
                continue
            include(head)
            source,target=head,pid
            generations: int | None=2 if member.head_code in (13,14) else (3 if member.head_code in (21,22) else 1)
            if member.head_code in (8,9,10,11,14,15,18,21):
                source,target=pid,head
            if member.head_code in (3,12,17,20,30):
                generations=0
            if member.head_code in (23,24,25,26):
                generations=None
            label=member.node.head_role+' of head'
            evidence=Reading(pid,'household_membership.r_relhead',str(member.head_code),Relationship(head,label))
            readings.append(evidence)
            edges.append(FamilyLink(source,target,LinkKind.HEAD,label,(evidence,),generations))
            adjacency.setdefault(head,set()).add(pid);adjacency.setdefault(pid,set()).add(head)
    elif nodes:
        notes.append('No unique resident head is recorded; relationships to the head are not attached to an assumed person.')
    return FamilyGraph(tuple(nodes[pid] for pid in sorted(nodes)),tuple(edges),tuple(readings),tuple(dict.fromkeys(notes)))


def family_svg(graph: FamilyGraph, urls: dict[int,str] | None = None, focus_pid: int | None = None) -> str:
    """Render a local Graphviz SVG. All labels are quoted as plain DOT strings. Without `urls` the cards carry no links."""
    def q(value: str) -> str:
        return json.dumps(value,ensure_ascii=False)
    lines=['digraph family {','graph [rankdir=TB, bgcolor="transparent", nodesep=.25, ranksep=.5, pad=.18];',
           'node [shape=box, style="rounded,filled", fontname="Arial", fontsize=12, margin=".1,.07", color="#b5c5ba", fillcolor="#f3f7f2", fontcolor="#203e31"];',
           'edge [fontname="Arial", fontsize=10, arrowsize=.7, penwidth=1.7];']
    for node in graph.nodes:
        symbol={'Male':'♂','Female':'♀'}.get(node.gender,'◇')
        heading=str(node.pid)
        description=[f'Person {node.pid}']
        rows=[]
        if node.in_roster:
            heading+=' · '+(f'{node.age}y' if node.age is not None else '—')
            description.append((f'{node.age} years' if node.age is not None else 'Age not recorded')+' · '+node.gender)
            description.extend([node.head_role,node.residency if node.in_selection else 'Roster-listed · outside current filter','Marital: '+node.marital_status])
            rows.append(f'<TR><TD><FONT POINT-SIZE="11">{escape(node.head_role)}</FONT></TD></TR>')
            residency='Non-resident' if node.residency=='Roster: No' else node.residency
            if not node.in_selection:
                residency='Outside current filter'
            status=residency
            if node.marital_status!='Not recorded':
                status+=' · '+node.marital_status
            rows.append(f'<TR><TD><FONT POINT-SIZE="10" COLOR="#586d60">{escape(status)}</FONT></TD></TR>')
        else:
            description.append(node.residency)
            rows.append('<TR><TD><FONT POINT-SIZE="10" COLOR="#586d60">Outside roster</FONT></TD></TR>')
        label='<TABLE BORDER="0" CELLBORDER="0" CELLSPACING="0" CELLPADDING="1"><TR><TD><FONT POINT-SIZE="16">'+symbol+'</FONT> <B>'+escape(heading)+'</B></TD></TR>'+''.join(rows)+'</TABLE>'
        attributes=[f'label=<{label}>',f'tooltip={q("; ".join(description))}',f'id="family-person-{node.pid}"']
        if not node.in_selection:
            attributes.extend(['style="rounded,dashed,filled"','fillcolor="#faf9f4"'])
        if node.pid==focus_pid:
            attributes.extend(['color="#17634f"','penwidth=2.5','fillcolor="#e0efe5"'])
        if node.indexed and urls is not None:
            attributes.append('URL='+q(escape(urls[node.pid],quote=True)))
        lines.append(f'p{node.pid} [{", ".join(attributes)}];')
    for index,edge in enumerate(graph.links):
        color={LinkKind.MOTHER:'#17634f',LinkKind.FATHER:'#39779a',LinkKind.MARRIED:'#9b4a75',LinkKind.COHABITING:'#9b4a75',LinkKind.PARTNER:'#8c7138',LinkKind.HEAD:'#87958a'}[edge.kind]
        attributes=[f'label={q(edge.label)}',f'color="{color}"',f'fontcolor="{color}"',f'id="family-link-{edge.kind.value}-{edge.source}-{edge.target}"',
            'tooltip='+q('; '.join(f'{r.person}: {r.field} = {r.raw}' for r in edge.evidence))]
        if edge.kind in (LinkKind.MARRIED,LinkKind.COHABITING,LinkKind.PARTNER):
            attributes.extend(['dir=none','penwidth=2.4'])
            if edge.kind!=LinkKind.MARRIED:
                attributes.append('style=dashed')
        elif edge.kind==LinkKind.HEAD:
            attributes.extend(['style=dotted','dir=none'])
        if edge.generations is None:
            attributes.append('constraint=false')
        elif edge.generations==0:
            attributes.append('constraint=false')
            lines.append(f'{{rank=same; p{edge.source}; p{edge.target};}}')
        else:
            attributes.append(f'minlen={edge.generations}')
        lines.append(f'p{edge.source} -> p{edge.target} [{", ".join(attributes)}];')
    lines.append('}')
    result=subprocess.run(['dot','-Tsvg'],input='\n'.join(lines),capture_output=True,text=True,check=True,timeout=5)
    ET.register_namespace('','http://www.w3.org/2000/svg')
    ET.register_namespace('xlink','http://www.w3.org/1999/xlink')
    root=ET.fromstring(result.stdout)
    root.set('role','group');root.set('aria-label','Recorded household parent, child and partner relationships')
    for node in graph.nodes:
        element=root.find(f'.//*[@id="family-person-{node.pid}"]')
        if element is not None:
            element.set('data-person-id',str(node.pid))
            element.set('data-roster-member','true' if node.in_roster and node.in_selection else 'false')
    for edge in graph.links:
        element=root.find(f'.//*[@id="family-link-{edge.kind.value}-{edge.source}-{edge.target}"]')
        if element is not None:
            element.set('data-source',str(edge.source));element.set('data-target',str(edge.target))
            element.set('data-kind',edge.kind.value);element.set('data-label',edge.label)
    names={url:f'Open person {pid} history' for pid,url in (urls or {}).items()}
    descriptions={} if urls is None else {urls[node.pid]:f'{node.gender}; '+(f'{node.age} years' if node.age is not None else 'Age not recorded')+f'; {node.head_role}; {node.residency}; Marital: {node.marital_status}' for node in graph.nodes if node.pid in urls}
    for anchor in root.iter('{http://www.w3.org/2000/svg}a'):
        href=anchor.attrib.get('{http://www.w3.org/1999/xlink}href')
        if href:
            anchor.set('href',href);anchor.set('role','link');anchor.set('tabindex','0')
            anchor.set('aria-label',names.get(href,'Open person history'))
            if href in descriptions:
                anchor.set('aria-description',descriptions[href])
    # Graphviz's points are more useful as CSS pixels for readable, scrollable cards.
    for dimension in ('width','height'):
        root.set(dimension,root.attrib[dimension].removesuffix('pt'))
    return ET.tostring(root,encoding='unicode')
