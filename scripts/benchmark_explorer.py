"""Measure real overview/cohort pagination against the running local explorer."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from statistics import median
from time import perf_counter
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class PaginationTiming:
    route: str
    initial_ms: float
    page_ms: tuple[float, ...]
    page_bytes: int

    @property
    def median_ms(self) -> float:
        return median(self.page_ms)


def request_timing(url: str, fragment: bool = False) -> tuple[float,int]:
    request=Request(url,headers={'X-NIDS-Fragment':'cohort-people'} if fragment else {})
    start=perf_counter()
    with urlopen(request,timeout=30) as response:
        size=len(response.read())
    return round((perf_counter()-start)*1000,1),size


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://127.0.0.1:8766')
    parser.add_argument('--max-median-ms',type=float,default=400)
    args=parser.parse_args()
    timings: list[PaginationTiming]=[]
    for route,fragment in (('/?wave=4',False),('/cohort?wave=1',True)):
        initial,_=request_timing(args.base_url+route)
        samples=tuple(request_timing(args.base_url+route+f'&page={page}',fragment) for page in (2,3,4))
        timings.append(PaginationTiming(route,initial,tuple(sample[0] for sample in samples),samples[-1][1]))
    print(json.dumps([asdict(timing)|{'median_ms':timing.median_ms} for timing in timings],indent=2))
    if any(timing.median_ms>args.max_median_ms for timing in timings):
        raise SystemExit(f'Pagination median exceeds {args.max_median_ms:g}ms')


if __name__=='__main__':
    main()
