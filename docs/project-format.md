# RC MetaStudio project format

An `.rcms` file is a ZIP archive containing `manifest.json`, `project.json`, and
`state.json`. It carries analysis data and portable workspace state. Keep exported
figures and reports separately.

Opening and saving a version 1 or 2 project upgrades it to version 3. Keep a copy
if you need the original format. The reader accepts structured `.rcms` projects
and rejects historical pickle projects.

A save error before replacement leaves the old project intact. If RC MetaStudio
reports that the new file was installed but durability could not be confirmed,
check the destination before retrying.

The [versioned JSON schemas](../src/rc_metastudio/project_schemas) define the
archive fields. The [archive implementation](../src/rc_metastudio/project/archive.py)
owns resource limits and integrity validation.
