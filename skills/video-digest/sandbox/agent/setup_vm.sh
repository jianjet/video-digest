#!/usr/bin/env bash
# setup_vm.sh - one-time setup of the sandbox VM (Ubuntu). Run it inside the VM, from the shared folder:
#   sudo bash /mnt/hgfs/inbox/setup/setup_vm.sh <PC host-only address> [proxy port]
# Before: the VM is on the host-only network and the filtering proxy runs on the PC (SETUP.md, "Sandbox").
# After: shut the VM down and retake the snapshot clean-base.
set -euo pipefail

PROXY_HOST="${1:?usage: sudo bash setup_vm.sh <PC host-only address> [proxy port]}"
PORT="${2:-3128}"
PROXY="http://${PROXY_HOST}:${PORT}"
HERE="$(cd "$(dirname "$0")" && pwd)"
NODE_VERSION="v20.18.1"

[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }

echo "== proxy: apt and every program that reads the environment go through ${PROXY}"
cat > /etc/apt/apt.conf.d/95vd-proxy <<EOF
Acquire::http::Proxy "${PROXY}";
Acquire::https::Proxy "${PROXY}";
EOF
for v in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY no_proxy NO_PROXY; do sed -i "/^${v}=/d" /etc/environment; done
{
  echo "http_proxy=${PROXY}"; echo "https_proxy=${PROXY}"; echo "HTTP_PROXY=${PROXY}"; echo "HTTPS_PROXY=${PROXY}"
  echo "no_proxy=localhost,127.0.0.1"; echo "NO_PROXY=localhost,127.0.0.1"
} >> /etc/environment
export http_proxy="${PROXY}" https_proxy="${PROXY}"

echo "== packages"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y open-vm-tools open-vm-tools-desktop python3 python3-pip git curl \
  ca-certificates xz-utils python3-gi

echo "== Node.js ${NODE_VERSION} from nodejs.org, checked against its published SHA-256"
cd /tmp
TARBALL="node-${NODE_VERSION}-linux-x64.tar.xz"
curl -fsSLO "https://nodejs.org/dist/${NODE_VERSION}/${TARBALL}"
curl -fsSLO "https://nodejs.org/dist/${NODE_VERSION}/SHASUMS256.txt"
grep " ${TARBALL}\$" SHASUMS256.txt | sha256sum -c -
tar -xJf "${TARBALL}" -C /usr/local --strip-components=1
node --version
npm config set proxy "${PROXY}" --location=global
npm config set https-proxy "${PROXY}" --location=global

echo "== user tester (passwordless sudo: installs need it; the VM is thrown away after each test)"
id tester >/dev/null 2>&1 || useradd -m -s /bin/bash tester
echo "tester ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/90-tester
chmod 440 /etc/sudoers.d/90-tester
mkdir -p /home/tester/work && chown tester:tester /home/tester/work

echo "== desktop: automatic login as tester (screenshots go through the desktop portal: vd_screenshot.py)"
GDM=/etc/gdm3/custom.conf
if [ -f "$GDM" ]; then
  sed -i '/^AutomaticLoginEnable/d;/^AutomaticLogin=/d;/^WaylandEnable/d' "$GDM"
  sed -i '/^\[daemon\]/a AutomaticLoginEnable=true\nAutomaticLogin=tester\nWaylandEnable=false' "$GDM"
fi

echo "== no screen lock (tester has no password, so a locked screen could never be unlocked)"
mkdir -p /etc/dconf/profile /etc/dconf/db/local.d
printf 'user-db:user\nsystem-db:local\n' > /etc/dconf/profile/user
printf '[org/gnome/desktop/screensaver]\nlock-enabled=false\n\n[org/gnome/desktop/session]\nidle-delay=uint32 0\n' \
  > /etc/dconf/db/local.d/00-vd-nolock
dconf update

echo "== shared folders at /mnt/hgfs on every boot"
mkdir -p /mnt/hgfs
grep -q "fuse.vmhgfs-fuse" /etc/fstab || echo ".host:/ /mnt/hgfs fuse.vmhgfs-fuse allow_other,defaults,nofail 0 0" >> /etc/fstab

echo "== agent service"
install -D -m 755 "${HERE}/vd_agent.py" /opt/vd-agent/vd_agent.py
install -D -m 755 "${HERE}/vd_screenshot.py" /opt/vd-agent/vd_screenshot.py
sed "s#PROXY_URL#${PROXY}#" "${HERE}/vd-agent.service" > /etc/systemd/system/vd-agent.service
systemctl daemon-reload
systemctl enable vd-agent

echo
echo "Done. Check, then shut down and retake the snapshot clean-base:"
echo "  1. reboot; after login, the PC sees outbox/agent-alive updated every few seconds"
echo "  2. curl -sI https://example.com            -> HTTP 200 (through the proxy)"
echo "  3. curl -sI --noproxy '*' https://example.com -> fails (no direct way out)"
echo "  4. curl -sI http://${PROXY_HOST}:80         -> 403 from the proxy, or refused"
