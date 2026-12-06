#!/usr/bin/env python3
"""Create matching Apple URL-filter Bloom and PIR inputs; no user browsing data.

Hashing and plist field layout follow Apple's public BloomFilterTool contract.
PIR keyword records use Apple's KeywordDatabase protobuf text format. The
registered PIR service must process exactly this input with PIRProcessDatabase.
"""
import argparse
import hashlib
import json
import math
import pathlib
import plistlib
import re
import secrets
import sys
import urllib.parse

MASK = 0xffffffff
APPLE_VALIDATION_URL = "www.apple.com/url-filter-test"
def sha(data):
    return hashlib.sha256(data).hexdigest()

def fnv1a(data):
    h = 0x811c9dc5
    for byte in data:
        h = ((h ^ byte) * 0x01000193) & MASK
    return h

def rot(value, shift):
    return ((value << shift) | (value >> (32 - shift))) & MASK

def murmur3(data, seed):
    h = seed
    def mix(k):
        return (rot((k * 0xcc9e2d51) & MASK, 15) * 0x1b873593) & MASK
    length = len(data) // 4 * 4
    for offset in range(0, length, 4):
        h ^= mix(int.from_bytes(data[offset:offset+4], 'little'))
        h = (rot(h, 13) * 5 + 0xe6546b64) & MASK
    if length < len(data):
        h ^= mix(int.from_bytes(data[length:], 'little'))
    h ^= len(data)
    h = ((h ^ (h >> 16)) * 0x85ebca6b) & MASK
    h = ((h ^ (h >> 13)) * 0xc2b2ae35) & MASK
    return h ^ (h >> 16)

def make_bloom(entries, seed, tolerance=0.001):
    count = len(entries)
    if not 1 <= count <= 1_000_000 or not 0 < tolerance < 1 or not 0 <= seed <= MASK:
        raise ValueError('invalid Bloom parameters')
    bits = math.ceil(-count * math.log(tolerance) / math.log(2)**2)
    hashes = math.ceil(bits / count * math.log(2))
    if bits > 8*1024*1024*8 or not 1 <= hashes <= 32:
        raise ValueError('Bloom exceeds supported bounds')
    raw = bytearray((bits + 7)//8)
    for item in entries:
        data = item.encode('ascii')
        a, b = fnv1a(data), murmur3(data, seed)
        for i in range(hashes):
            index = ((a + i*b) & MASK) % bits
            raw[index//8] |= 1 << (index%8)
    return dict(itemCount=count, falsePositiveTolerance=tolerance, murmurSeed=seed,
                bitCount=bits, byteCount=len(raw), hashCount=hashes, data=bytes(raw))

def canonical_entries(source):
    result = set()
    for line in source.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        # Entries follow the default Apple sub-URL format: domain[:port][/path...].
        # Require ASCII/Punycode supplied by the policy owner, no wildcard, regex,
        # authentication, schemes, or non-canonical host names.
        if len(line) > 2048 or not line.isascii() or any(ord(c) < 33 or ord(c) == 127 for c in line) or any(c in line for c in ('*','\\','"')) or '://' in line:
            raise ValueError('invalid policy entry; expected canonical ASCII sub-URL')
        parts = urllib.parse.urlsplit('//' + line)
        host = parts.hostname
        if not host or not re.fullmatch(r'[a-z0-9-]+(?:[.][a-z0-9-]+)+', host) or parts.username is not None or parts.password is not None:
            raise ValueError('invalid domain')
        authority = host + (':' + str(parts.port) if parts.port is not None else '')
        if parts.netloc != authority:
            raise ValueError('use lower-case canonical domain and port')
        if re.search(r'%(?![0-9a-fA-F]{2})',line):
            raise ValueError('invalid percent encoding')
        result.add(line)
    if not result:
        raise ValueError('refuse empty policy')
    return sorted(result)

def endpoint(value, *, production=False):
    p = urllib.parse.urlsplit(value)
    if p.scheme != 'https' or not p.hostname or p.username is not None or p.password is not None or p.query or p.fragment:
        raise ValueError('registered HTTPS endpoint required')
    if production and (p.path or p.port is not None or p.netloc != p.hostname
                       or not re.fullmatch(r"[a-z0-9-]+(?:[.][a-z0-9-]+)+", p.hostname)):
        raise ValueError("production PIR endpoint must be a bare HTTPS hostname")
    return value

def emit(entries, output, provider, server, issuer, purpose, seed):
    if not re.fullmatch(r'[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)+[.]URLFilter', provider):
        raise ValueError('provider bundle identifier required')
    server, issuer = endpoint(server, production=purpose == "production"), endpoint(issuer, production=purpose == "production")
    if purpose == 'production' and (provider.endswith('.URLFilterLab.URLFilter') or any(urllib.parse.urlsplit(v).hostname in {'example.com','example.org','example.net','localhost'} for v in (server,issuer))):
        raise ValueError('test configuration cannot be production')
    # Use Apple's app identifier, not the control provider's identifier.
    app = provider[:-len(".URLFilter")]
    entries = canonical_entries("\n".join(entries))
    if purpose == "production":
        if not any(e != APPLE_VALIDATION_URL for e in entries):
            raise ValueError("production policy requires actual entries beyond Apple validation")
        entries = sorted(set(entries) | {APPLE_VALIDATION_URL})
    # Choose a power-of-two shard count, bounded by Apple's current 65,536 limit.
    target = max(1, math.ceil(len(entries) / 50000))
    shard_count = 1 << (target - 1).bit_length()
    if shard_count > 65536:
        raise ValueError("too many PIR shards")
    usecase = app + ".url.filtering"
    out = pathlib.Path(output)
    out.mkdir(parents=True, exist_ok=False)
    bloom = plistlib.dumps(make_bloom(entries, seed), fmt=plistlib.FMT_BINARY)
    db = ''.join('rows {\n  keyword: '+json.dumps(e,ensure_ascii=True)+'\n  value: "1"\n}\n' for e in entries).encode('ascii')
    identity = dict(schema=1,purpose=purpose,providerBundleIdentifier=provider,
                    applicationBundleIdentifier=app,pirUsecase=usecase,shardCount=shard_count,
                    pirServerURL=server,privacyPassIssuerURL=issuer,bloomSHA256=sha(bloom),pirInputSHA256=sha(db))
    identity['datasetID'] = sha(json.dumps(identity,sort_keys=True,separators=(',',':')).encode())
    files = {'bloom_filter.plist':bloom,'input.txtpb':db,
             'policy_manifest.json':(json.dumps(identity,indent=2,sort_keys=True)+'\n').encode(),
             'url-config.json':(json.dumps({'inputDatabase':'input.txtpb','outputDatabase':'url-SHARD_ID.bin','outputPirParameters':'url-SHARD_ID.params.txtpb','rlweParameters':'n_4096_logq_27_28_28_logt_5','sharding':{'shardCount':shard_count},'databaseType':'keyword','trialsPerShard':5},indent=2)+'\n').encode(),
             'service-usecase.json':(json.dumps({'fileStem':'url','name':usecase,'shardCount':shard_count,'note':'Verify generated shard files before deployment. Configure Privacy Pass and service authentication via protected deployment settings. No credentials generated.'},indent=2)+'\n').encode()}
    for n,v in files.items():
        (out/n).write_bytes(v)
    return {'datasetID':identity['datasetID'],'entries':len(entries),'bloomBytes':len(bloom),'purpose':purpose}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=pathlib.Path)
    parser.add_argument('--output',required=True,type=pathlib.Path)
    parser.add_argument('--provider-bundle-id',required=True)
    parser.add_argument('--pir-server',required=True)
    parser.add_argument('--privacy-pass-issuer',required=True)
    parser.add_argument('--purpose',required=True,choices=('test','production'))
    parser.add_argument('--seed',type=int)
    args=parser.parse_args()
    entries=canonical_entries(args.input.read_text())
    seed=args.seed if args.seed is not None else secrets.randbits(32)
    print(json.dumps(emit(entries,args.output,args.provider_bundle_id,args.pir_server,args.privacy_pass_issuer,args.purpose,seed)))

if __name__=='__main__':
    main()
