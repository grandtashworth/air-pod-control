#!/bin/bash
# Install from the repository packaging/repository.sh made, with the files it
# made for users and every signature checked. Run it as root in a throwaway
# container:  docker run --rm -v "$PWD:/src:ro" fedora:45 bash /src/tests/repository.sh /src/site
set -euo pipefail
site=$1 name=air-pod-control
fail() { echo "FAIL  $1"; exit 1; }

# The same files, pointed at the copy here instead of the web.
if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  sed "s|^URIs: .*/apt\$|URIs: file://$site/apt|" "$site/$name.sources" >/etc/apt/sources.list.d/$name.sources
  apt-get update -qq --error-on=any || fail "apt does not accept the repository"
  apt-get install -y -qq --no-install-recommends $name >/dev/null
  apt-cache policy $name | grep -q "file:$site/apt stable/main" || fail "it did not come from the repository"
  dpkg-query -W $name
else
  sed -e "s|^baseurl=.*|baseurl=file://$site/rpm|" -e "s|^gpgkey=.*|gpgkey=file://$site/$name.asc|" \
    "$site/$name.repo" >/etc/yum.repos.d/$name.repo
  dnf install -y -q --setopt=install_weak_deps=False $name >/tmp/dnf.log 2>&1 ||
    { cat /tmp/dnf.log; fail "dnf does not accept the repository"; }
  # gpgcheck=1 has checked it; this is that there was something to check.
  [ "$(rpm -q $name --qf '%{RSAHEADER:pgpsig}')" != "(none)" ] || fail "the package is not signed"
  [ "$(dnf repoquery -q --installed --qf '%{from_repo}' $name)" = $name ] || fail "it did not come from the repository"
  rpm -q $name
fi
echo "ok    installs from the repository, signed"
