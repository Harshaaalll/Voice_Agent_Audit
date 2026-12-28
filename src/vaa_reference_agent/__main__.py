"""`python -m vaa_reference_agent` runs the reference agent server (see `--help`)."""

import sys

from vaa_reference_agent.server import main

main(sys.argv[1:])
