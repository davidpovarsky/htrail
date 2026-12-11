'use strict';
// Shared by the isolated clients. Explicit version selection never rewrites the
// old manifests, and every client checks the exact plan-selected bytes itself.
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const sha = body => crypto.createHash('sha256').update(body).digest('hex');
function read(root, env = process.env) {
  const selected = !!env.PURELINE_ACCEPTANCE_PUBLIC_MANIFEST || !!env.PURELINE_ACCEPTANCE_PLACEHOLDER_MANIFEST;
  const publicPath = env.PURELINE_ACCEPTANCE_PUBLIC_MANIFEST || path.join(root, 'fixtures-public.json');
  const placeholderPath = env.PURELINE_ACCEPTANCE_PLACEHOLDER_MANIFEST || path.join(root, 'failure-placeholders.json');
  if (selected) {
    const generation = path.dirname(publicPath);
    if (!env.PURELINE_ACCEPTANCE_PUBLIC_MANIFEST || !env.PURELINE_ACCEPTANCE_PLACEHOLDER_MANIFEST ||
        path.dirname(generation) !== path.join(root, 'expected-manifests') ||
        !/^[a-z0-9-]{1,60}$/.test(path.basename(generation)) || path.dirname(placeholderPath) !== generation ||
        path.basename(publicPath) !== 'fixtures-public.json' || path.basename(placeholderPath) !== 'failure-placeholders.json' ||
        !/^[a-f0-9]{64}$/.test(env.PURELINE_ACCEPTANCE_FIXTURE_SHA256 || '') ||
        !/^[a-f0-9]{64}$/.test(env.PURELINE_ACCEPTANCE_PLACEHOLDER_SHA256 || '')) throw Error('versioned_fixture_identity_required');
  }
  function bounded(file) {
    const stat = fs.lstatSync(file);
    if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 1024 * 1024 || fs.realpathSync(file) !== file) throw Error('bounded_regular_fixture_manifest_required');
    const body = fs.readFileSync(file);
    if (body.length !== stat.size) throw Error('fixture_manifest_changed_during_read');
    return body;
  }
  const publicBytes = bounded(publicPath), placeholderBytes = bounded(placeholderPath);
  if (selected && (sha(publicBytes) !== env.PURELINE_ACCEPTANCE_FIXTURE_SHA256 ||
                   sha(placeholderBytes) !== env.PURELINE_ACCEPTANCE_PLACEHOLDER_SHA256)) throw Error('plan_selected_fixture_hash_mismatch');
  const publicManifest = JSON.parse(publicBytes), placeholderManifest = JSON.parse(placeholderBytes);
  if (publicManifest.schema !== 1 || placeholderManifest.schema !== 1 ||
      placeholderManifest.fixture_manifest_sha256 !== sha(publicBytes)) throw Error('matching_placeholder_manifest_required');
  return {publicBytes, placeholderBytes, publicManifest, placeholderManifest, publicPath, placeholderPath};
}
module.exports = {read};
