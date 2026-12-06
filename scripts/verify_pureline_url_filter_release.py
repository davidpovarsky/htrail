#!/usr/bin/env python3
"""Release-time gate for the opt-in Pureline native URL filter."""
import argparse
import hashlib
import json
import pathlib
import plistlib
import sys
import urllib.parse

def sha(data):
    return hashlib.sha256(data).hexdigest()

def verify(directory, provider, server, issuer):
    policy = json.loads((directory / 'policy_manifest.json').read_text())
    raw = (directory / 'bloom_filter.plist').read_bytes()
    assert policy['schema'] == 1 and policy['purpose'] == 'production', 'production policy required'
    assert policy['providerBundleIdentifier'] == provider
    assert provider.endswith('.URLFilter')
    assert policy['applicationBundleIdentifier'] == provider[:-len('.URLFilter')]
    assert policy['pirUsecase'] == policy['applicationBundleIdentifier'] + '.url.filtering'
    shards = policy['shardCount']
    assert type(shards) is int and 1 <= shards <= 65536 and shards & (shards - 1) == 0
    for key, value in [('pirServerURL', server), ('privacyPassIssuerURL', issuer)]:
        parts = urllib.parse.urlsplit(value)
        assert parts.scheme == 'https' and parts.hostname and parts.username is None and parts.password is None and not parts.query and not parts.fragment and not parts.path and parts.port is None and parts.netloc == parts.hostname, 'registered bare HTTPS endpoint required'
        assert parts.hostname not in ('example.com', 'example.org', 'example.net', 'localhost'), 'test endpoint prohibited'
        assert policy[key] == value, 'PIR configuration differs from dataset'
    assert sha(raw) == policy['bloomSHA256']
    identity = dict(policy)
    ident = identity.pop('datasetID')
    assert ident == sha(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()), 'dataset identity mismatch'
    assert len(policy['pirInputSHA256']) == 64 and all(c in '0123456789abcdef' for c in policy['pirInputSHA256'])
    bloom = plistlib.loads(raw)
    assert 0 < len(raw) <= 12*1024*1024
    assert 0 < bloom['itemCount'] <= 1_000_000
    assert 0 < bloom['bitCount'] <= 8*1024*1024*8 and 1 <= bloom['hashCount'] <= 32
    assert 0 <= bloom['murmurSeed'] <= 0xffffffff
    assert len(bloom['data']) == bloom['byteCount'] == (bloom['bitCount']+7)//8 and any(bloom['data'])
    return ident

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--directory', type=pathlib.Path, required=True)
    p.add_argument('--provider-bundle-id', required=True)
    p.add_argument('--pir-server', required=True)
    p.add_argument('--privacy-pass-issuer', required=True)
    args = p.parse_args()
    try:
        print('Pureline URL policy verified:', verify(args.directory, args.provider_bundle_id, args.pir_server, args.privacy_pass_issuer))
    except (OSError, ValueError, KeyError, AssertionError) as e:
        print('Native URL filter release gate failed: ' + (str(e) or type(e).__name__), file=sys.stderr)
        sys.exit(1)
