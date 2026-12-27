Official devices
================

The devices that Scalar supports officially, and the builds that the Updater offers them.

- `devices/<codename>.json`: name and maintainer of a device
- `builds/<codename>.json`: the latest build, read by the Updater

The zips are in the releases of [ota](https://github.com/prjkt-scalar/ota/releases).

Adding a device
---------------

Your device must boot Scalar with working calls, data, Wi-Fi, audio, camera and SELinux enforcing.
Its device, vendor and kernel sources must be public.

Send a pull request with two files.

`devices/<codename>.json`:
```json
{
  "name": "Device name",
  "maintainer": "Your GitHub name"
}
```
`builds/<codename>.json`:
```json
[]
```

Publishing a build
------------------

Sync the tree after your device is merged, then build with your own signing keys:
```
export RELEASE_TYPE=OFFICIAL
brunch <codename>
```
Install the zip on your device first. Then, from this repository, with the
[GitHub CLI](https://cli.github.com/) signed in:
```
./release.py path/to/Scalar-<version>-OFFICIAL-<codename>.zip --changelog changes.txt
```
This uploads the zip to [ota](https://github.com/prjkt-scalar/ota/releases) and updates
`builds/<codename>.json`. Users get the update once that file is pushed to this branch.

GitHub does not accept files of 2 GiB or more.
