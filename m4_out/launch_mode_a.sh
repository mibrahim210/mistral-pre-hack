#!/usr/bin/env bash
set -e
cd /home/ardu/ardupilot
. /home/ardu/.profile
WINDOWS_SIM_IP=$(ip route show default | awk '{print $3; exit}')
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cp "$SCRIPT_DIR/mode-a-timing.parm" /home/ardu/m4-mode-a-timing.parm
exec Tools/autotest/sim_vehicle.py -v ArduCopter -f airsim-copter \
  --console --no-rebuild --no-extra-ports \
  --add-param-file=/home/ardu/m4-mode-a-timing.parm \
  --sim-address="$WINDOWS_SIM_IP" \
  --out="udp:$WINDOWS_SIM_IP:14550" \
  -A "--sim-address=$WINDOWS_SIM_IP --sim-port-in=9003 --sim-port-out=9002" \
  --mavproxy-args="--daemon"
