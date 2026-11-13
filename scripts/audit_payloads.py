"""Measure representative responses for every explorer data route."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import gzip
import json
from pathlib import Path
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Endpoint:
    name: str
    path: str


ENDPOINTS = (
    Endpoint('overview', '/?wave=3'),
    Endpoint('person_source', '/people/720561?wave=3&domain=finances'),
    Endpoint('person_adult', '/people/720561?wave=3&module=adult'),
    Endpoint('household', '/households/2/218183?residents=0'),
    Endpoint('household_story', '/people/720561/households?wave=2&residents=0'),
    Endpoint('ambiguous_story', '/people/316891/households?wave=1'),
    Endpoint('cohort', '/cohort?wave=2&age_min=20&age_max=30&gender=1'),
    Endpoint('variables', '/variables?q=income&catalog_wave=3'),
    Endpoint('saved_cohorts', '/saved-cohorts'),
    Endpoint('id_suggestions', '/lookup/suggestions?kind=person&wave=3&q=720'),
    Endpoint('variable_suggestions', '/search/suggestions?scope=variables&q=income&catalog_wave=3'),
    Endpoint('field_suggestions', '/search/suggestions?scope=fields&wave=3&module=individual_derived&q=wage'),
    Endpoint('people_csv', '/export.csv?wave=2&age_min=20&age_max=20&gender=1'),
    Endpoint('cohort_csv', '/cohort.csv?wave=2&age_min=20&age_max=20&gender=1'),
    Endpoint('health', '/health'),
)


@dataclass(frozen=True)
class Measurement:
    name: str
    path: str
    status: int
    bytes: int
    gzip_bytes: int
    inline_variable_definitions: int
    svg_documents: int


def measure(origin: str, endpoint: Endpoint) -> Measurement:
    request = Request(origin.rstrip('/') + endpoint.path, headers={'Accept': 'application/json'})
    with urlopen(request, timeout=30) as response:
        body = response.read()
        return Measurement(endpoint.name, endpoint.path, response.status, len(body),
                           len(gzip.compress(body, mtime=0)), body.count(b'"source_name":'),
                           body.count(b'<svg'))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', default='http://127.0.0.1:8767')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    results = [measure(args.origin, endpoint) for endpoint in ENDPOINTS]
    args.output.write_text(json.dumps([asdict(result) for result in results], indent=2) + '\n')
    for result in results:
        print(f'{result.name:24s} {result.bytes:9,d} bytes {result.gzip_bytes:8,d} gzip {result.inline_variable_definitions:4d} definitions {result.svg_documents:2d} SVG')


if __name__ == '__main__':
    main()
