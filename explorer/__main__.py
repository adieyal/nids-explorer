"""Run the explorer on loopback: uv run python -m explorer."""
import argparse

from .app import create_app

parser = argparse.ArgumentParser(description='Run the local, read-only NIDS explorer')
parser.add_argument('--port',type=int,default=8766)
args = parser.parse_args()
create_app(warm=True).run(host='127.0.0.1',port=args.port,debug=False)
