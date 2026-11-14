"""Kinship routes (docs/design/phase6.md §11.1): a person's mother, father and partner in each wave."""

from __future__ import annotations

from flask import Blueprint, Response, jsonify

from explorer.modules.kinship import KinshipFacade, PersonNotFound, RelativeEntry


def kinship_routes(kinship: KinshipFacade) -> Blueprint:
    blueprint = Blueprint('kinship', __name__)

    @blueprint.get('/people/<int:pid>/relatives')
    def relatives(pid: int) -> Response:
        found = kinship.relatives(pid)
        waves = [
            {'wave': wave.wave, 'hhid': wave.hhid, 'relatives': [entry_json(entry) for entry in wave.relatives]}
            for wave in found.waves
        ]
        return jsonify({'pid': found.pid, 'waves': waves})

    @blueprint.errorhandler(PersonNotFound)
    def person_not_found(error: PersonNotFound) -> tuple[Response, int]:
        return jsonify({'error': {'status': 404, 'message': str(error)}}), 404

    return blueprint


def entry_json(entry: RelativeEntry) -> dict[str, object]:
    """`missing` appears only when `status` is null."""
    found: dict[str, object] = {
        'relation': entry.relation.value,
        'pid': entry.pid,
        'hhid': entry.hhid,
        'status': entry.status.value if entry.status is not None else None,
    }
    if entry.missing is not None:
        found['missing'] = entry.missing
    found['source'] = entry.source
    return found
