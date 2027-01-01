#!/bin/bash
# Make the apt and dnf repository from the packages in DIST, signed with the
# secret key in $GNUPGHOME, and the two files that point a system at it.
#
#   packaging/repository.sh DIST OUT URL
#
# Needs apt-ftparchive (apt-utils), createrepo_c, rpmsign (rpm) and gpg.
# tests/repository.sh installs from what it makes.
set -euo pipefail
[ $# = 3 ] || { echo "usage: $0 DIST OUT URL" >&2; exit 2; }
here=$(realpath "$(dirname "$0")") dist=$(realpath "$1") url=${3%/}
mkdir -p "$2"
out=$(realpath "$2")
name=air-pod-control title="Air Pod Control"
key=$(gpg --batch --list-secret-keys --with-colons | awk -F: '$1 == "fpr" { print $10; exit }')
[ -n "$key" ] || { echo "no secret key in ${GNUPGHOME:-~/.gnupg}" >&2; exit 1; }
sign() { gpg --batch --yes --local-user "$key" --digest-algo SHA512 "$@"; }

# apt. The package suits every processor, and apt looks under its own.
processors="amd64 arm64 armhf i386"
mkdir -p "$out/apt/pool/main"
cp "$dist"/*.deb "$out/apt/pool/main/"
(
  cd "$out/apt"
  for p in $processors; do
    mkdir -p "dists/stable/main/binary-$p"
    apt-ftparchive packages pool/main >"dists/stable/main/binary-$p/Packages"
    gzip -9nk "dists/stable/main/binary-$p/Packages"
  done
  # Written outside the directory it lists, so it does not list itself.
  apt-ftparchive \
    -o APT::FTPArchive::Release::Origin="$title" \
    -o APT::FTPArchive::Release::Label="$title" \
    -o APT::FTPArchive::Release::Suite=stable \
    -o APT::FTPArchive::Release::Codename=stable \
    -o APT::FTPArchive::Release::Architectures="$processors" \
    -o APT::FTPArchive::Release::Components=main \
    release dists/stable >Release
  mv Release dists/stable/Release
  sign --clearsign -o dists/stable/InRelease dists/stable/Release
  sign --armor --detach-sign -o dists/stable/Release.gpg dists/stable/Release
)

# dnf: the package and the metadata are both signed.
mkdir -p "$out/rpm"
cp "$dist"/*.rpm "$out/rpm/"
rpmsign --addsign --define "_gpg_name $key" --define "_gpg_digest_algo sha256" "$out"/rpm/*.rpm >/dev/null
createrepo_c --quiet --general-compress-type=gz "$out/rpm"
sign --armor --detach-sign -o "$out/rpm/repodata/repomd.xml.asc" "$out/rpm/repodata/repomd.xml"

# What a system needs to use it. The apt source carries the key inside it.
gpg --batch --armor --export-options export-minimal --export "$key" >"$out/$name.asc"
{
  printf 'Types: deb\nURIs: %s/apt\nSuites: stable\nComponents: main\nSigned-By:\n' "$url"
  sed -e 's/^$/./' -e 's/^/ /' "$out/$name.asc"
} >"$out/$name.sources"
cat >"$out/$name.repo" <<END
[$name]
name=$title
baseurl=$url/rpm
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=$url/$name.asc
END

version=$(sed -n 's/^Version: //p' "$out/apt/dists/stable/main/binary-amd64/Packages" | head -1)
cp "$here/icons/256.png" "$out/icon.png"
sed -e "s|@URL@|$url|g" -e "s|@VERSION@|${version%-*}|g" -e "s|@KEY@|$key|g" "$here/repository.html" >"$out/index.html"
echo "repository for $version, signed by $key"
