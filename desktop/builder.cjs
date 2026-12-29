// The packaging settings of package.json, with the version of the release tag. package.json itself is not changed.
const { build, version } = require('./package.json')
const { releaseVersion } = require('./src/main/manifest.ts')

module.exports = { ...build, extraMetadata: { version: releaseVersion(process.env.KAKAPO_UPDATE_TAG, version) } }
