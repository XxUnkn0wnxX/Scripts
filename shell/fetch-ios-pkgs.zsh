#!/usr/bin/env zsh

# Foundation of this script came from a MacRumors post by bogdanw:
# https://forums.macrumors.com/threads/itunes-software-updates.2416893/page-3?post=33894235#post-33894235

usage() {
  cat <<'USAGE'
Usage: fetch-ios-pkgs.zsh [--dry-run | --download-only | --restart] [--debug [FILE]]

No arguments     Verify versions, download packages, install CoreTypes then
                 MobileDevice and AppleKIS when applicable, and attempt restart.
--dry-run        Check Apple metadata and installed versions without installing.
--download-only  Verify and save packages in ~/Downloads without installing.
--restart        Restart usbmuxd only, without downloading or installing packages.
--debug [FILE]   Trace discovery or recovery on stderr. Create or overwrite a .log or .txt.
                 Debug alone still installs. Use --dry-run --debug for a preview.
-h, --help       Show this help without fetching anything.

Equal versions reinstall. Downgrades or uncertain comparisons block installation.
The system's SeedCatalogs.plist is optional and read only. Requires OS X 10.10 or later
with JavaScript for Automation and Foundation available through osascript.
Apple packages have their own macOS requirements; see docs/shell/fetch-ios-pkgs.md.
USAGE
}

# Keep diagnostics out of the line-oriented catalog and selection results.
discovery_message() {
  print -ru2 -- "$1"
  if [[ -n "${ios_log_file:-}" ]] && ! print -ru3 -- "$1" 2>/dev/null; then
    ios_log_file=''
    print -ru2 -- 'Warning: debug log write failed. Continuing with console diagnostics.'
  fi
}

discovery_debug() {
  [[ "${ios_debug:-0}" == 1 ]] || return 0
  discovery_message "[debug] $1"
}

open_discovery_log() {
  setopt localoptions noclobber
  local pending
  # On Zsh 5.0.5 a successful redirection preserves the previous exit status.
  if [[ ! -e "$1" && ! -L "$1" ]] && exec 3> "$1"; then
    return 0
  elif [[ ! -L "$1" && -f "$1" && -w "$1" ]]; then
    # Replace the name with a private file. Never truncate a hard-linked target.
    pending="${1:h}/.fetch-ios-debug.$$.$RANDOM.$RANDOM"
    if [[ ! -e "$pending" && ! -L "$pending" ]] && exec 3> "$pending"; then
      replace_file "$pending" "$1" && return 0
      exec 3>&-
      /bin/rm -f "$pending"
    fi
  fi
  print -ru2 -- "Cannot create or replace debug log. Choose a writable regular file: $1"
  return 1
}

# JXA/Foundation keeps plist and XML parsing native, including on older Macs.
# All downloaded code is data. Match only known Apple distribution predicates.
# Zsh 5.0.5 misparses quotes and parentheses in a heredoc inside $(...).
run_catalog_parser() {
  /usr/bin/osascript -l JavaScript - "${ios_debug:-0}" "$@" <<'JXA'
ObjC.import('Foundation');

function fail(message) { throw new Error(message); }
function check(ok, message) { if (!ok) fail(message); }
function warn(message) { console.log('Warning: ' + message); }
var tracing = false;
function trace(message) { if (tracing) console.log('[debug] ' + message); }
function maintenance(message) { console.log('Maintenance: ' + message + ' The script may need an update.'); }
function knownRule(ok, message) {
    if (!ok) fail('Maintenance: ' + message + '. The script may need an update.');
}
// Only show bounded field names, never arbitrary values from a new manifest.
function fieldNames(object) {
    return Object.keys(object).filter(function (key) {
        return /^[A-Za-z][A-Za-z0-9_.-]{0,63}$/.test(key);
    }).slice(0, 16);
}
function dict(v) { return v && typeof v === 'object' && !Array.isArray(v) && !(v instanceof Date); }
function readText(file) {
    var text = $.NSString.stringWithContentsOfFileEncodingError(file, $.NSUTF8StringEncoding, null);
    check(!text.isNil(), 'Cannot read ' + file);
    return ObjC.unwrap(text);
}
function save(file, value) {
    check($(value).writeToFileAtomicallyEncodingError(file, true, $.NSUTF8StringEncoding, null),
          'Cannot write ' + file);
}
function plist(file) {
    var data = $.NSData.dataWithContentsOfFile(file);
    check(!data.isNil(), 'Cannot read plist: ' + file);
    return plistData(data, file);
}
function plistData(data, file) {
    var object = $.NSPropertyListSerialization.propertyListWithDataOptionsFormatError(data, 0, null, null);
    check(!object.isNil(), 'Malformed plist: ' + file);
    var root = ObjC.deepUnwrap(object);
    check(dict(root), 'Expected a plist dictionary: ' + file);
    return root;
}
function xml(file, rootName) {
    var source = readText(file);
    check(!/<!DOCTYPE|<!ENTITY/i.test(source), 'Unexpected XML declaration');
    var doc = $.NSXMLDocument.alloc.initWithXMLStringOptionsError($(source),
        $.NSXMLNodeLoadExternalEntitiesNever, null);
    check(!doc.isNil() && ObjC.unwrap(doc.rootElement.name) === rootName, 'Invalid ' + rootName + ' XML');
    return doc.rootElement;
}
function attr(node, key) {
    var value = node.attributeForName(key);
    return value.isNil() ? null : ObjC.unwrap(value.stringValue);
}
function content(node) { return ObjC.unwrap(node.stringValue).trim(); }
function children(node, name) {
    var list = node.elementsForName(name), result = [];
    for (var i = 0; i < list.count; ++i) result.push(list.objectAtIndex(i));
    return result;
}
function one(node, name) {
    var found = children(node, name);
    check(found.length === 1, 'Expected one ' + name);
    return found[0];
}
function validVersion(value) {
    return typeof value === 'string' && /^[0-9]+(?:\.[0-9]+)*$/.test(value);
}
// Decimal strings avoid octal interpretation and rounding long version fields.
function compare(a, b) {
    check(validVersion(a) && validVersion(b), 'Cannot compare versions ' + a + ' and ' + b);
    var left = a.split('.'), right = b.split('.');
    for (var i = 0; i < Math.max(left.length, right.length); ++i) {
        var x = (left[i] || '0').replace(/^0+/, ''), y = (right[i] || '0').replace(/^0+/, '');
        if (x.length !== y.length) return x.length > y.length ? 1 : -1;
        if (x !== y) return x > y ? 1 : -1;
    }
    return 0;
}
function appleURL(value) {
    if (typeof value !== 'string' || /[\x00-\x20\x7f\\]/.test(value) ||
        !/^https?:\/\/(?:swscan|swdist|swcdn|updates\.cdn)\.apple\.com\//.test(value)) return null;
    return value.replace(/^http:/, 'https:');
}
function basename(value) {
    return typeof value === 'string' ? value.split(/[?#]/)[0].split('/').pop() : '';
}
function packageInfo(pkg) {
    var name = basename(pkg.URL);
    if (!/^[A-Za-z0-9][A-Za-z0-9_.-]*\.pkg$/.test(name)) return null;
    return {name:name, url:appleURL(pkg.URL), meta:appleURL(pkg.MetadataURL),
            size:pkg.Size, digest:pkg.Digest};
}

// The lookup service supplies versions only. Never use a URL or an eligibility
// decision from the release list. Apple's OS X indexes use major.minor keys.
function publicCatalogKeys(file, host, compat) {
    function releaseKey(version) {
        if (typeof version !== 'string' ||
            !/^[1-9][0-9]{1,3}(?:\.(?:0|[1-9][0-9]{0,3})){0,3}$/.test(version)) return null;
        var parts = version.split('.');
        if (parts[0] === '10') return parts.length > 1 ? parts.slice(0, 2).join('.') : null;
        return parts[0];
    }
    var keys = [], limit = 12;
    function add(key) {
        if (key && keys.indexOf(key) === -1) keys.push(key);
    }
    if (file) {
        try {
            var data = JSON.parse(readText(file));
            var releases = data && data.PublicAssetSets && data.PublicAssetSets.macOS;
            if (dict(data)) trace('Release manifest fields: ' + fieldNames(data).join(', '));
            if (dict(data) && !Array.isArray(releases))
                maintenance('Apple release metadata has no usable PublicAssetSets.macOS list.');
            check(Array.isArray(releases), 'Missing public macOS releases');
            var invalid = false, families = Object.create(null);
            releases.forEach(function (release) {
                var key = dict(release) && releaseKey(release.ProductVersion);
                if (key) families[key] = true;
                else invalid = true;
            });
            keys = Object.keys(families);
            if (invalid && !keys.length)
                maintenance('No macOS release record has a recognised ProductVersion.');
            check(keys.length, 'No usable public macOS releases');
            if (invalid) warn('Ignored malformed Apple release records. Catalog coverage may be incomplete.');
            keys.sort(function (a, b) { return compare(b, a); });
            trace('Public macOS families: ' + keys.slice(0, limit).join(', '));
            if (keys.length > limit) {
                warn('Limiting public discovery to the newest ' + limit + ' release families plus this Mac.');
                keys.length = limit;
            }
        } catch (e) {
            warn('Cannot read Apple release information. Public discovery is limited to this Mac’s catalog families.');
        }
    }
    // Keep both outside the lookup limit. A system compatibility alias is a
    // catalog key only and must never be used as the target OS version.
    var family = releaseKey(host), alias = releaseKey(compat);
    add(family);
    if (alias && alias !== family && compare(compat, host) < 0) {
        add(alias);
        trace('Compatibility alias: ' + alias);
    }
    trace('Host family ' + family + '. Catalog order: ' + keys.join(', '));
    return keys.join('\n');
}

function candidates(dir, catalogs) {
    var seen = Object.create(null), bad = Object.create(null);
    catalogs.forEach(function (file) {
        var products, source = basename(file);
        try {
            var catalog = plist(file);
            products = catalog.Products;
            trace(source + ' fields: ' + fieldNames(catalog).join(', '));
            if (!dict(products)) {
                maintenance(source + ' has no Products dictionary. Skipping this catalog.');
                return;
            }
        } catch (e) { warn('Skipping catalog: ' + e.message); return; }
        var ids = Object.keys(products), foundPackages = false;
        trace(source + ': ' + ids.length + ' catalog products');
        ids.forEach(function (id) {
            var p = products[id];
            if (!dict(p) || !Array.isArray(p.Packages)) { bad[id] = true; return; }
            foundPackages = true;
            var packages = p.Packages.filter(dict).map(packageInfo).filter(Boolean);
            if (!packages.some(function (pkg) { return pkg.name === 'CoreTypes.pkg'; })) {
                bad[id] = true;
                if (packages.some(function (pkg) { return /^MobileDeviceOnDemand/.test(pkg.name); }))
                    warn('Skipping incomplete product ' + JSON.stringify(id) + ': missing CoreTypes.pkg.');
                return;
            }
            try {
                check(/^[A-Za-z0-9_-]+$/.test(id), 'Invalid product ID');
                check(p.PostDate instanceof Date && isFinite(p.PostDate.getTime()), 'Invalid PostDate');
                knownRule(dict(p.Distributions) && (p.Distributions.English || p.Distributions.en),
                          'Unrecognised Distributions format');
                var dist = appleURL(p.Distributions.English || p.Distributions.en);
                check(dist && /\.dist$/.test(basename(dist)), 'Missing or unsafe distribution URL');
                if (!seen[id]) p.Packages.filter(dict).forEach(function (item) {
                    var name = basename(item.URL);
                    if (!/^[A-Za-z0-9_.-]+\.pkg$/.test(name) || typeof item.MetadataURL === 'string') return;
                    var alternatives = fieldNames(item).filter(function (key) {
                        return /metadata|manifest|packageinfo/i.test(key);
                    });
                    if (alternatives.length)
                        maintenance(id + ' has unfamiliar metadata for ' + name + ': ' + alternatives.join(', ') + '.');
                });
                var unique = [], keys = Object.create(null);
                packages.forEach(function (pkg) {
                    var key = JSON.stringify(pkg);
                    if (keys[key]) { warn('Product ' + id + ': duplicate package URLs were deduplicated.'); return; }
                    keys[key] = true;
                    unique.push(pkg);
                });
                unique.sort(function (a,b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; });
                check(unique.length >= 2 && unique.length <= 8, 'Incomplete or unexpected package set');
                var entry = {id:id, date:p.PostDate.toISOString().replace('.000Z','Z'), dist:dist, packages:unique};
                if (seen[id] && JSON.stringify(seen[id]) !== JSON.stringify(entry)) fail('Conflicting catalogs');
                trace(source + ': ' + (seen[id] ? 'repeat ' : 'candidate ') + id + ' ' + entry.date +
                      ' [' + unique.map(function (pkg) { return pkg.name; }).join(', ') + ']');
                seen[id] = entry;
            } catch (e) {
                bad[id] = true;
                warn('Skipping product ' + JSON.stringify(id) + ': ' + e.message);
            }
        });
        if (ids.length && !foundPackages)
            maintenance(source + ' contains products but no recognised Packages lists.');
    });
    var list = Object.keys(seen).filter(function (id) {
        if (bad[id]) warn('Discarding conflicting catalog records for ' + id);
        return !bad[id];
    }).map(function (id) { return seen[id]; });
    list.sort(function (a,b) {
        return Date.parse(b.date) - Date.parse(a.date) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
    });
    trace('Distinct candidates in date order: ' + (list.map(function (p) { return p.id; }).join(', ') || 'none'));
    check(list.length, 'No complete device support products in the available catalogs.');
    save(dir + '/candidates.json', JSON.stringify(list));
    return list.map(function (p, i) {
        if (i && p.date === list[i-1].date) warn('Equal PostDate values. Trying ascending product ID.');
        return [i, p.id, p.dist].concat(p.packages.map(function (pkg) {
            return pkg.meta && /\.pkm$/.test(basename(pkg.meta)) ? pkg.meta : '-';
        })).join('\t');
    }).join('\n');
}

// Match full function bodies, including the failure branch. An extra condition,
// a different return value or a newly introduced installer check is not safe to guess.
function predicates(root, choice, host) {
    var script = children(root, 'script').map(function (node) {
        knownStructure(node, [], []);
        var source = content(node);
        // A line break after return changes its value. Keep literal contents
        // and word boundaries intact when normalising the formatting.
        check(!/\breturn[^\S\r\n\u2028\u2029]*[\r\n\u2028\u2029]/.test(source),
              'Unexpected line break after return');
        return source.replace(/(["'])([^"'\\\r\n]*)\1|["']|\s+/g, function (token, quote, literal, offset) {
            if (quote) return "'" + literal + "'";
            check(token !== '"' && token !== "'", 'Unrecognised script literal');
            // Do not turn separated tokens into a word, operator or decimal.
            var adjacent = source.charAt(offset-1) + source.charAt(offset+token.length);
            return /\w\w|[<>]=|\|\||\d\.|\.\d/.test(adjacent) ? ' ' : '';
        });
    }).join('');
    function consume(pattern, reason) {
        var match = pattern.exec(script);
        knownRule(match, 'Unrecognised ' + reason);
        script = script.slice(match[0].length);
        return match;
    }
    knownStructure(one(root,'volume-check'), ['script'], []);
    knownRule(attr(one(root,'volume-check'),'script') === 'VolumeCheck()' &&
          !children(root,'installation-check').length, 'Unsupported installation check');
    consume(/^function VolumeCheck\(prefix\)\{var myTargetSystemVersion=\(my\.target\.systemVersion\|\|system\.files\.plistAtPath\(my\.target\.mountpoint\+'\/System\/Library\/CoreServices\/SystemVersion\.plist'\)\);/, 'volume check');
    var count = 0;
    while (script.indexOf('if(') === 0) {
        var gate = consume(/^if\(!myTargetSystemVersion\|\|system\.compareVersions\(myTargetSystemVersion\.ProductVersion,'([0-9.]+)'\)([<>]=?)0\)\{my\.result\.message=system\.localizedStringWithFormat\('ERROR_[A-Za-z0-9_]+','[0-9.]+'\);my\.result\.type='Fatal';return false;\}/, 'macOS requirement');
        var delta = compare(host, gate[1]);
        check(!({'<':delta<0, '>':delta>0, '<=':delta<=0, '>=':delta>=0})[gate[2]],
              'Incompatible macOS ' + host + ' (excluded ' + gate[2] + ' ' + gate[1] + ')');
        ++count;
    }
    check(count, 'Missing macOS requirement');
    consume(/^return true;\}/, 'volume check result');
    // Visibility suppresses the offer on an up-to-date Mac. Equality must allow reinstallation.
    knownRule(attr(choice,'visible') === 'Plist0(my.target.mountpoint)', 'Unknown offer predicate');
    var visibility = consume(/^function Plist0\(prefix\)\{var plist=system\.files\.plistAtPath\(prefix\+'\/System\/Library\/PrivateFrameworks\/MobileDevice\.framework\/Versions\/A\/Resources\/Info\.plist'\);if\(!plist\)\{return true;\}var plistKeyValue=plist\['CFBundleVersion'\];if\(!plistKeyValue\)\{return true;\}if\(system\.compareVersions\(plistKeyValue,'([0-9.]+)'\)>=0\)\{return false;\}return true;\}/, 'framework visibility check');
    check(validVersion(visibility[1]), 'Invalid framework version');
    var kisActive = null;
    if (script) {
        // An unquoted JS number such as 13.10 would lose its trailing zero.
        // Accept simple numeric bounds and quoted dotted version strings.
        var kis = consume(/^function Script1\(prefix\)\{if\(system\.compareVersions\(system\.version\.ProductVersion,(?:'([0-9.]+)'|([1-9][0-9]*(?:\.[0-9])?))\)(>=|>|<=|<)0\)\{return true;\}return false;\}/, 'component predicate');
        var cmp = compare(host, kis[1] || kis[2]);
        kisActive = ({'>=':cmp>=0, '>':cmp>0, '<=':cmp<=0, '<':cmp<0})[kis[3]];
    }
    knownRule(script === '', 'Additional unknown distribution code');
    return {mobile:visibility[1], kis:kisActive};
}

function packageRole(id) {
    var m = /^com\.apple\.pkg\.(MobileDeviceOnDemand|MobileDeviceSU2|CoreTypes|AppleKIS)\.([A-Za-z0-9]+)$/.exec(id);
    knownRule(m, 'Unknown package identifier ' + (/^[A-Za-z0-9_.-]{1,128}$/.test(id) ? id : '(invalid)'));
    return {role:m[1].indexOf('MobileDevice') === 0 ? 'MobileDevice' : m[1], build:m[2]};
}
// Only use system bundle locations under known Apple trees. Compare these
// records again with the signed PackageInfo, independently of offer visibility.
function bundleVersions(info, role) {
    var result = [], found = Object.create(null);
    children(info, 'bundle-version').forEach(function (section) {
        children(section, 'bundle').forEach(function (item) {
            var id = attr(item, 'id'), ver = attr(item, 'CFBundleVersion');
            var path = (attr(item, 'path') || '').replace(/^\.\//, '/').replace(/^\/Library\/Apple\//, '/');
            check(/^com\.apple\.[\w.-]+$/.test(id) && !found[id] && validVersion(ver),
                  'Invalid or duplicate bundle version for ' + id);
            check(/^\/System\/Library\/(?:PrivateFrameworks|CoreServices|Extensions)\/[A-Za-z0-9_./-]+$/.test(path) &&
                  !/(?:^|\/)\.{1,2}(?:\/|$)|\/\//.test(path), 'Unrecognised bundle location for ' + id);
            if (/\.framework(?:\/Versions\/[A-Za-z0-9]+)?$/.test(path)) {
                path += '/Resources/Info.plist';
            } else {
                check(/\.(bundle|kext|app|xpc)$/.test(path), 'Unrecognised bundle type for ' + id);
                path += '/Contents/Info.plist';
            }
            found[id] = true;
            result.push({identifier:id, version:ver, path:path});
        });
    });
    check(result.length, 'Missing bundle metadata for ' + role);
    if (role === 'CoreTypes') check(found['com.apple.MobileDevices'], 'Missing MobileDevices version');
    if (role === 'AppleKIS')
        check(found['com.apple.DeviceInterface'] && found['com.apple.AppleDeviceInterfaceClient'],
              'Missing AppleKIS bundle versions');
    return result.sort(function (a,b) {return a.identifier < b.identifier ? -1 : 1;});
}

function knownStructure(node, attributes, elements) {
    var attrs = node.attributes, i;
    for (i = 0; i < attrs.count; ++i) {
        var key = ObjC.unwrap(attrs.objectAtIndex(i).name);
        knownRule(attributes.indexOf(key) !== -1, 'Unknown distribution attribute: ' + key);
    }
    for (i = 0; i < node.childCount; ++i) {
        var child = node.childAtIndex(i);
        if (child.kind === $.NSXMLElementKind) {
            var name = ObjC.unwrap(child.name);
            knownRule(elements.indexOf(name) !== -1, 'Unknown distribution requirement: ' + name);
        }
    }
}
function resolve(dir, index, host, arch) {
    check(validVersion(host) && host.indexOf('.') > 0 && /^(x86_64|arm64)$/.test(arch), 'Unknown host');
    var product = JSON.parse(readText(dir + '/candidates.json'))[index];
    var root = xml(dir + '/' + index + '.dist', 'installer-gui-script');
    knownStructure(root, ['minSpecVersion'], ['options','title','volume-check','pkg-ref','tags','platforms',
                   'choices-outline','choice','script','localization']);
    knownRule(attr(root,'minSpecVersion') === '1', 'Unknown distribution specification');
    // The known Apple distributions list i386 for both legacy platforms,
    // including on ARM. Only hostArchitectures describes the supported CPUs.
    if (children(root,'platforms').length) {
        var platforms = one(root,'platforms');
        knownStructure(platforms, [], ['client','server']);
        ['client','server'].forEach(function (name) {
            var platform = one(platforms, name);
            knownStructure(platform, ['arch'], []);
            knownRule(attr(platform,'arch') === 'i386' && !content(platform), 'Unknown platform requirement');
        });
    }
    var choice = one(root,'choice'), options = one(root,'options');
    knownStructure(options, ['hostArchitectures','customize','visibleOnlyForPredicate'], []);
    knownStructure(choice, ['id','title','description','description-mime-type','secondaryDescription',
                   'suDisabledGroupID','start_selected','versStr','visible'], ['pkg-ref']);
    var cpus = (attr(options,'hostArchitectures') || '').split(',').map(function (s) {return s.trim();});
    check(cpus.indexOf(arch) !== -1, 'Unsupported host architecture ' + arch);
    knownRule(attr(choice,'start_selected') === 'true' && attr(choice,'id'), 'Unknown choice conditions');
    var outlines = children(root,'choices-outline');
    check(outlines.length, 'Missing choice outline');
    outlines.forEach(function (group) {
        knownStructure(group, ['ui'], ['line']);
        var line = one(group,'line');
        knownStructure(line, ['choice'], []);
        knownRule(attr(line,'choice') === attr(choice,'id'), 'Unknown choice outline');
    });
    var rules = predicates(root, choice, host);
    var wanted = Object.create(null), build, byId = Object.create(null), inactive = Object.create(null);
    var linkedKIS = false;
    children(choice,'pkg-ref').forEach(function (ref) {
        knownStructure(ref, ['id','auth','packageIdentifier','active','version','installKBytes'], []);
        var id = attr(ref,'id'), part = packageRole(id), role = part.role, name = content(ref);
        check(!byId[id] && (!build || part.build === build) && attr(ref,'packageIdentifier') === id,
              'Duplicate or mismatched product identity');
        build = part.build;
        var active = attr(ref,'active');
        knownRule(active === null || (role === 'AppleKIS' && active === 'Script1(my.target.mountpoint)' &&
              rules.kis !== null), 'Unknown component conditions');
        if (role === 'AppleKIS') {
            knownRule(name === 'AppleKIS.pkg', 'Unexpected AppleKIS filename');
            linkedKIS = active !== null;
        }
        byId[id] = {name:name, active:active};
        if (active !== null && !rules.kis) { inactive[name] = true; return; }
        var matches = [];
        product.packages.forEach(function (pkg,j) { if (pkg.name === name) matches.push(j); });
        check(matches.length === 1 && !wanted[role], 'Missing or ambiguous ' + role + ' package');
        var j = matches[0], pkg = product.packages[j];
        check(pkg.url && pkg.meta && typeof pkg.size === 'number' && pkg.size > 0 &&
              Math.floor(pkg.size) === pkg.size && pkg.size < 9007199254740992 &&
              typeof pkg.digest === 'string' && /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/i.test(pkg.digest),
              'Invalid URL, size or digest for ' + name);
        var info = xml(dir + '/' + index + '.' + j + '.pkm', 'pkg-info');
        var version = attr(info,'version');
        check(attr(info,'identifier') === id && validVersion(version) &&
              (!attr(ref,'version') || attr(ref,'version') === version), 'Unverified package metadata for ' + name);
        check((role === 'CoreTypes' && name === 'CoreTypes.pkg') ||
              (role === 'AppleKIS' && name === 'AppleKIS.pkg') ||
              (role === 'MobileDevice' && !/^(CoreTypes|AppleKIS)\.pkg$/i.test(name)),
              'Conflicting component name ' + name);
        pkg.id = id;
        pkg.role = role;
        pkg.version = version;
        pkg.bundles = bundleVersions(info, role);
        if (role === 'MobileDevice') {
            // Current releases sometimes omit the primary framework from PKM.
            // Retain the distribution's threshold separately in that case.
            pkg.frameworkVersion = rules.mobile;
            pkg.bundles.forEach(function (bundle) {
                if (bundle.identifier === 'com.apple.mobiledevice')
                    check(compare(bundle.version, rules.mobile) === 0, 'Conflicting MobileDevice versions');
            });
        }
        byId[id].version = version;
        wanted[role] = pkg;
    });
    check(linkedKIS === (rules.kis !== null), 'Unlinked AppleKIS predicate');
    children(root,'pkg-ref').forEach(function (ref) {
        knownStructure(ref, ['id','auth','installKBytes','version','packageIdentifier'], ['must-close']);
        var item = byId[attr(ref,'id')], version = attr(ref,'version');
        check(item && (!attr(ref,'packageIdentifier') || attr(ref,'packageIdentifier') === attr(ref,'id')) &&
              (!version || !item.version || version === item.version) &&
              (!content(ref) || content(ref) === item.name), 'Conflicting package declarations');
    });
    var core = wanted.CoreTypes, mobile = wanted.MobileDevice, kis = wanted.AppleKIS;
    check(core && mobile, 'Missing MobileDevice/CoreTypes pair');
    var selected = [core, mobile];
    if (kis) selected.push(kis);
    product.packages.forEach(function (pkg) {
        knownRule(inactive[pkg.name] || selected.indexOf(pkg) !== -1, 'Unrecognised or ambiguous package ' + pkg.name);
    });
    save(dir + '/selection.json', JSON.stringify({packages:selected}));
    save(dir + '/downloads', selected.map(function (pkg) {
        return [pkg.name, pkg.url, pkg.size, pkg.digest.toLowerCase()].join('\t');
    }).join('\n') + '\n');
    var fields = [product.id, product.date, core.url, mobile.url, mobile.name];
    if (kis) fields.push(kis.url);
    return fields.join('\n');
}

function verifyEmbedded(dir) {
    JSON.parse(readText(dir + '/selection.json')).packages.forEach(function (pkg) {
        var info = xml(dir + '/' + pkg.role + '/PackageInfo', 'pkg-info');
        check(attr(info,'identifier') === pkg.id && attr(info,'version') === pkg.version,
              pkg.name + ' does not match the selected package identity and version');
        var bundles = bundleVersions(info, pkg.role);
        check(JSON.stringify(bundles) === JSON.stringify(pkg.bundles), 'Bundle metadata mismatch for ' + pkg.name);
    });
}

// A missing component is fine. A broken link or an inaccessible parent is
// inconclusive. Avoid bridging NSError ** through Ref() on legacy JXA.
function bundleExists(fm, file) {
    if (fm.fileExistsAtPath(file)) return true;
    var bundle = file.replace(/(?:\/Versions\/[^/]+)?\/(?:Resources|Contents)\/Info\.plist$/, '');
    check(!fm.fileExistsAtPath(bundle), 'Installed bundle has no readable version: ' + file);
    var child, parent = file;
    do {
        child = parent.slice(parent.lastIndexOf('/') + 1);
        parent = parent.slice(0, parent.lastIndexOf('/')) || '/';
    } while (parent !== '/' && !fm.fileExistsAtPath(parent));
    var entries = fm.contentsOfDirectoryAtPathError(parent, null);
    check(!entries.isNil() && !entries.containsObject($(child)), 'Cannot inspect ' + file);
    return false;
}

// pkgutil emits one XML plist per match. Check the entire response against
// an independent inventory so a partial query cannot look like a fresh Mac.
function splitReceipts(folder) {
    var pending = Object.create(null);
    readText(folder + '.ids').trim().split('\n').forEach(function (id) {
        check(/^com\.apple\.pkg\.[A-Za-z0-9._-]+$/.test(id), 'Invalid receipt identifier');
        pending[id] = true;
    });
    var parts = readText(folder + '.xml').split('</plist>');
    check(!parts.pop().trim(), 'Incomplete receipt data');
    parts.forEach(function (part) {
        var text = part.trim() + '</plist>';
        var id = plistData($(text).dataUsingEncoding($.NSUTF8StringEncoding), 'receipt').pkgid;
        check(pending[id], 'Unexpected or duplicate receipt: ' + id);
        save(folder + '/' + id + '.plist', text);
        delete pending[id];
    });
    check(!Object.keys(pending).length, 'Missing installed receipt data');
}

function receiptOrder(a, b) {
    // Two observed versions of Apple's per-build package timestamp format.
    var stamp = /^1\.0\.0\.0\.(?:1\.)?(\d{10})$/;
    var x = stamp.exec(a), y = stamp.exec(b);
    if (Boolean(x) !== Boolean(y)) return null;
    return x && y ? compare(x[1], y[1]) : compare(a, b);
}

function compareInstalled(selection, folder, root) {
    var fm = $.NSFileManager.defaultManager, files = fm.contentsOfDirectoryAtPathError(folder, null);
    check(!files.isNil() && fm.fileExistsAtPath(root), 'Cannot inspect installed software');
    var names = ObjC.deepUnwrap(files), blocked = false, messages = [];
    JSON.parse(readText(selection)).packages.forEach(function (pkg) {
        var newest = null, newer = false, older = false, equal = false, uncertain = false;
        function observe(installed, available, label) {
            var delta = compare(installed, available);
            if (delta > 0) {
                newer = true;
                messages.push('  ' + label + ' ' + installed + ' is newer than ' + available);
            } else if (delta < 0) older = true;
            else equal = true;
        }
        var families = pkg.role === 'MobileDevice' ? ['MobileDeviceOnDemand','MobileDeviceSU2','MobileDeviceSU'] : [pkg.role];
        names.forEach(function (file) {
            var id = file.replace(/\.plist$/, '');
            if (!families.some(function (name) {
                var prefix = 'com.apple.pkg.' + name;
                return id === prefix || id.indexOf(prefix + '.') === 0;
            })) return;
            var receipt = plist(folder + '/' + file);
            check(receipt.pkgid === id && validVersion(receipt['pkg-version']), 'Invalid receipt for ' + id);
            var version = receipt['pkg-version'];
            // Every build must be comparable and safe, regardless of directory order.
            var delta = receiptOrder(version, pkg.version);
            if (delta === null) {
                uncertain = true;
                messages.push('  Incomparable receipt versions for ' + id + ': ' + version + ' and ' + pkg.version);
                return;
            }
            if (delta > 0) {
                newer = true;
                messages.push('  ' + id + ' ' + version + ' is newer than ' + pkg.version);
            } else if (delta === 0) equal = true;
            if (newest === null || receiptOrder(version, newest) > 0) newest = version;
        });
        // A matching build and older history together still mean reinstall.
        older = newest !== null && !equal && !newer;
        var bundles = pkg.bundles.slice();
        if (pkg.frameworkVersion && !bundles.some(function (b) {return b.identifier === 'com.apple.mobiledevice';}))
            bundles.push({identifier:'com.apple.mobiledevice', version:pkg.frameworkVersion,
                          path:'/System/Library/PrivateFrameworks/MobileDevice.framework/Versions/A/Resources/Info.plist'});
        bundles.forEach(function (bundle) {
            ['', '/Library/Apple'].forEach(function (prefix) {
                var file = root.replace(/\/$/, '') + prefix + bundle.path;
                if (!bundleExists(fm, file)) return;
                var actual = plist(file);
                check(actual.CFBundleIdentifier === bundle.identifier, 'Unexpected bundle identity at ' + file);
                observe(actual.CFBundleVersion, bundle.version, bundle.identifier);
            });
        });
        blocked = blocked || newer || uncertain;
        var action = newer ? 'BLOCKED downgrade' : uncertain ? 'BLOCKED uncertain version' :
                     older ? 'upgrade' : equal ? 'reinstall' : 'install';
        var summary = uncertain ? 'incomparable' : (newest || 'absent');
        messages.push(pkg.role + ': ' + action + ' (receipt ' + summary + ', package ' + pkg.version + ')');
    });
    if (blocked) fail(messages.join('\n') + '\nInstallation blocked by the installed versions.');
    return messages.join('\n');
}

function perform(argv) {
    switch (argv[0]) {
    case 'seed':
        var seed = plist(argv[1]), fields = fieldNames(seed);
        trace('Seed manifest fields: ' + (fields.join(', ') || 'none'));
        var extra = fields.filter(function (name) {
            return /seed|catalog|manifest/i.test(name) && !/^(Customer|Developer|Public)Seed$/.test(name);
        });
        if (!Object.prototype.hasOwnProperty.call(seed, 'DeveloperSeed'))
            maintenance('SeedCatalogs.plist has no DeveloperSeed field.');
        else if (typeof seed.DeveloperSeed !== 'string')
            maintenance('SeedCatalogs.plist has an unfamiliar DeveloperSeed value type.');
        else if (extra.length)
            maintenance('Unfamiliar seed fields ignored: ' + extra.join(', ') + '.');
        var url = appleURL(seed.DeveloperSeed);
        check(url && /^https:\/\/swscan\.apple\.com\//.test(url), 'Missing or invalid DeveloperSeed catalog URL.');
        return url.replace(/\.gz$/, '');
    case 'public-keys': return publicCatalogKeys(argv[1], argv[2], argv[3]);
    case 'candidates': return candidates(argv[1], argv.slice(2));
    case 'receipts': splitReceipts(argv[1]); return;
    case 'resolve': return resolve(argv[1], argv[2], argv[3], argv[4]);
    case 'compare': return compareInstalled(argv[1], argv[2], argv[3]);
    case 'verify': verifyEmbedded(argv[1]); return;
    default: fail('Unknown metadata operation');
    }
}
// A known rejection (for example a newer product's OS requirement) should
// print as an ordinary diagnostic, without osascript's script error boilerplate.
function run(argv) {
    tracing = argv.shift() === '1';
    try { return perform(argv); }
    catch (e) { return 'REJECT: ' + e.message; }
}
JXA
}

read_catalog_data() {
  local output line parser_status=0
  # Copy only discovery diagnostics, never shell traces or installer output.
  if [[ -n "${ios_log_file:-}" && "$1" == (seed|public-keys|candidates) ]]; then
    output="$(run_catalog_parser "$@" 2> "$work_dir/parser.log")" || parser_status=$?
    while IFS= read -r line; do
      discovery_message "$line"
    done < "$work_dir/parser.log"
    (( parser_status == 0 )) || return "$parser_status"
  else
    output="$(run_catalog_parser "$@")" || return $?
  fi
  if [[ "$output" == 'REJECT: '* ]]; then
    if [[ "$1" == (seed|public-keys|candidates) ]]; then
      discovery_message "${output#REJECT: }"
    else
      print -ru2 -- "${output#REJECT: }"
    fi
    return 1
  fi
  [[ -z "$output" ]] || print -r -- "$output"
}

seed_catalog_root() { print -r -- /System/Library/PrivateFrameworks/Seeding.framework; }

seed_catalog_readable() {
  [[ -f "$1" && -r "$1" ]]
}

get_catalog_url() {
  local candidate url root previous=''
  root="$(seed_catalog_root)" || return 1
  local -aU candidates
  candidates=(
    "$root/Resources/SeedCatalogs.plist"
    "$root/Versions/Current/Resources/SeedCatalogs.plist"
    "$root"/Versions/*/Resources/SeedCatalogs.plist(N)
  )
  for candidate in "${candidates[@]}"; do
    discovery_debug "Checking seed path $candidate"
    seed_catalog_readable "$candidate" || continue
    # Resources and Versions/Current often resolve to the same file.
    [[ -n "$previous" && "$candidate" -ef "$previous" ]] && continue
    previous="$candidate"
    if url="$(read_catalog_data seed "$candidate")" && [[ -n "$url" ]]; then
      discovery_debug "Using DeveloperSeed from $candidate"
      print -r -- "$url"
      return 0
    fi
  done
  return 1
}

get_macos_version() {
  SYSTEM_VERSION_COMPAT=0 /usr/bin/sw_vers -productVersion
}

get_macos_name() { SYSTEM_VERSION_COMPAT=0 /usr/bin/sw_vers -productName; }
get_kernel_name() { /usr/bin/uname -s; }
get_compat_version() { SYSTEM_VERSION_COMPAT=1 /usr/bin/sw_vers -productVersion; }

print_password_visibility_notice() {
  if (( EUID == 0 )); then
    return 0
  fi
  local message='Password is invisible as you type.'
  if [[ -t 1 && "${TERM:-dumb}" != dumb ]]; then
    printf '\033[3m%s\033[0m\n' "$message"
  else
    print -r -- "$message"
  fi
}

read_arm64_capability() {
  /usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null
}

read_rosetta_translation() {
  /usr/sbin/sysctl -n sysctl.proc_translated 2>/dev/null
}

read_uname_architecture() {
  /usr/bin/uname -m 2>/dev/null
}

get_hardware_architecture() {
  local arm64_capability rosetta_translation raw_architecture
  if arm64_capability="$(read_arm64_capability)"; then
    if [[ "$arm64_capability" == 1 ]]; then
      print -r -- arm64
      return 0
    fi
  fi
  if rosetta_translation="$(read_rosetta_translation)"; then
    if [[ "$rosetta_translation" == 1 ]]; then
      print -r -- arm64
      return 0
    fi
  fi
  if ! raw_architecture="$(read_uname_architecture)" || [[ -z "$raw_architecture" ]]; then
    print -u2 -- 'Failed to determine the hardware architecture.'
    return 1
  fi
  case "$raw_architecture" in
    arm64|arm64e) print -r -- arm64 ;;
    x86_64) print -r -- x86_64 ;;
    *)
      print -u2 -- "Unsupported hardware architecture: $raw_architecture."
      return 1
      ;;
  esac
}

is_valid_product_version() {
  local value="$1" component
  local -a components

  [[ -n "$value" && "$value" != .* && "$value" != *. && "$value" != *..* ]] || return 1
  components=("${(s:.:)value}")
  (( ${#components} >= 2 && ${#components} <= 4 )) || return 1
  [[ "$components[1]" == [1-9]<-> ]] || return 1
  for component in "${components[@]}"; do
    [[ "$component" == <-> && "$component" != 0<-> && ${#component} -le 4 ]] || return 1
  done
}

# Consult Apple even after a native hit. Older catalogs can omit compatible builds.
get_public_catalog_keys() {
  local lookup="$1/releases.json" compat
  discovery_debug 'Looking up PublicAssetSets.macOS at https://gdmf.apple.com/v2/pmv'
  if ! fetch_apple_file 'https://gdmf.apple.com/v2/pmv' "$lookup"; then
    discovery_message 'Warning: Apple release lookup unavailable. Public discovery is limited to this Mac’s catalog families.'
    lookup=''
  fi
  compat="$(get_compat_version 2>/dev/null)" || compat=''
  read_catalog_data public-keys "$lookup" "$2" "$compat"
}

fetch_apple_file() {
  local url="$1" out="$2" limit="${3:-33554432}" timeout=90
  local -a display
  display=(-sS)
  case "$url" in
    https://gdmf.apple.com/v2/pmv)
      (( $# == 2 )) || return 1
      limit=2097152
      timeout=20
      ;;
    https://(swscan|swdist|swcdn|updates.cdn).apple.com/*) ;;
    *) print -u2 -- 'Refusing an untrusted download URL.'; return 1 ;;
  esac
  if (( $# == 3 )); then
    timeout=1800
    display=(--show-error --progress-bar)
  fi
  # Reject redirects rather than trusting a different origin. Disable .curlrc
  # and glob expansion so a catalog value cannot add transfers or write paths.
  curl -q -f --globoff --proto '=https' --location --max-redirs 0 \
    --retry 2 --retry-delay 1 --connect-timeout 12 --max-time "$timeout" \
    --max-filesize "$limit" "${display[@]}" -o "$out" "$url"
}

select_catalog_product() (
  umask 077
  local dir="$1" host="$2" arch="$3" rows row index dist result metadata
  shift 3
  local -a fields
  local j
  rows="$(read_catalog_data candidates "$dir" "$@")" || return 1
  for row in "${(@f)rows}"; do
    fields=("${(@ps:\t:)row}")
    index=$fields[1]
    dist=$fields[3]
    discovery_debug "Product $fields[2] distribution ${dist%%[?#]*}"
    if ! fetch_apple_file "$dist" "$dir/$index.dist"; then
      discovery_message "Warning: could not fetch the distribution for $fields[2]."
      continue
    fi
    # An inactive AppleKIS entry may be unavailable. Resolution requires
    # metadata for every active component and never borrows from another ID.
    for (( j=4; j<=${#fields}; ++j )); do
      metadata="$dir/$index.$((j-4)).pkm"
      if [[ "$fields[$j]" == - ]]; then
        discovery_debug "Product $fields[2] has no recognised metadata URL for component $((j-3))"
        continue
      fi
      discovery_debug "Product $fields[2] package metadata ${fields[$j]%%[?#]*}"
      if ! fetch_apple_file "$fields[$j]" "$metadata"; then
        discovery_debug "Product $fields[2] metadata transfer failed for component $((j-3))"
        /bin/rm -f "$metadata" || return 1
      fi
    done
    if result="$(read_catalog_data resolve "$dir" "$index" "$host" "$arch" 2>&1)"; then
      discovery_debug "Product $fields[2] passed distribution and metadata checks for $host ($arch)"
      print -r -- "$result"
      return 0
    fi
    discovery_message "Warning: skipping product $fields[2]. $result"
  done
  discovery_message 'No complete, compatible MobileDevice/CoreTypes product could be verified.'
  return 1
)

installed_root() { print -r -- /; }
install_lock_path() { print -r -- /private/tmp/.fetch-ios-pkgs.install.lock; }

package_lock_id() {
  [[ -d "$1" && ! -L "$1" && -O "$1" ]] && /usr/bin/stat -f '%d:%i' "$1"
}

acquire_package_lock() {
  local dir reason id
  case "$1" in
    downloads) dir="$target_dir/.fetch-ios-pkgs.lock"; reason='active download or installation' ;;
    install) dir="$(install_lock_path)" || return 1; reason='installation or restart' ;;
    *) return 1 ;;
  esac
  if ! /bin/mkdir "$dir" 2>/dev/null; then
    print -ru2 -- "Cannot acquire $dir. Check for another $reason."
    return 1
  fi
  if ! id="$(package_lock_id "$dir")" || [[ -z "$id" ]]; then
    print -ru2 -- "Cannot verify the new lock. Check $dir before retrying."
    return 1
  fi
  if [[ "$1" == downloads ]]; then
    lock_id="$id"
    lock_dir="$dir"
  else
    install_lock_id="$id"
    install_lock="$dir"
  fi
}

check_package_lock() {
  [[ -n "$2" && "$(package_lock_id "$1")" == "$2" ]] && return 0
  print -ru2 -- "Warning: lock changed or could not be verified. Leaving $1 untouched."
  return 1
}

release_package_lock() {
  [[ -n "$1" ]] || return 0
  check_package_lock "$1" "$2" || return 1
  # Pin the directory before clearing metadata. A rename must never redirect
  # recursive deletion into another run's lock. Stay on this volume.
  if ! ( builtin cd -qP -- "$1" &&
         [[ "$(package_lock_id .)" == "$2" ]] &&
         /usr/bin/find -x . -mindepth 1 -delete ); then
    print -ru2 -- "Warning: could not safely clear lock $1. Check it before retrying."
    return 1
  fi
  check_package_lock "$1" "$2" || return 1
  /bin/rmdir "$1" || print -ru2 -- "Warning: could not remove lock $1. Check it before retrying."
}

# The installer reopens verified files by path. A private child alone cannot
# protect that path if another account can rename it in a shared TMPDIR.
staging_parent_is_safe() {
  local owner
  [[ -d "$1" && ! -L "$1" && -k "$1" ]] || return 1
  owner="$(/usr/bin/stat -f '%u' "$1")" && [[ "$owner" == 0 ]]
}

receipt_database() { /usr/sbin/pkgutil "$@"; }

snapshot_receipts() {
  local folder="$1" ids
  local pattern='^com[.]apple[.]pkg[.](CoreTypes|AppleKIS|MobileDeviceOnDemand|MobileDeviceSU2?)([.].*)?$'
  /bin/mkdir "$folder" || return 1
  ids="$(receipt_database --pkgs)" || return 1
  [[ -n "$ids" ]] || return 1
  # Use the same expression for both snapshots without requiring zsh/regex.
  /usr/bin/awk -v pattern="$pattern" '$0 ~ pattern' <<< "$ids" > "$folder.ids" || return 1
  [[ -s "$folder.ids" ]] || return 0
  receipt_database --regexp --pkg-info-plist "$pattern" > "$folder.xml" || return 1
  read_catalog_data receipts "$folder"
}

check_installed() {
  local dir="$1" target
  target="$(installed_root)" || return 1
  if ! snapshot_receipts "$dir/$2"; then
    print -u2 -- 'Could not read installed receipts. Installation blocked.'
    return 1
  fi
  read_catalog_data compare "$dir/selection.json" "$dir/$2" "$target"
}

package_signature() { LC_ALL=C /usr/sbin/pkgutil --check-signature "$1"; }

package_digest() {
  # Apple's Digest identifies the XAR table of contents, not the whole file.
  local report
  report="$(LC_ALL=C /usr/bin/xar -f "$1" --dump-toc-cksum)" || return 1
  print -r -- "$report" | /usr/bin/awk '$1 == "Checksum:" {print tolower($2)}'
}

extract_package_info() {
  # Only accept flat components. Extracting the XAR entries checks the
  # archived data against the signed table without running package scripts.
  local entry listing
  listing="$(/usr/bin/xar -tf "$1")" || return 1
  local -a files
  files=("${(@f)listing}")
  [[ "${files[(Ie)Payload]}" != 0 && "${files[(Ie)PackageInfo]}" != 0 ]] || return 1
  for entry in "${files[@]}"; do
    [[ "$entry" == (PackageInfo|Payload|Bom|Scripts) ]] || return 1
  done
  /usr/bin/xar -xf "$1" -C "$2" || return 1
  [[ -f "$2/PackageInfo" && ! -L "$2/PackageInfo" && -s "$2/Payload" ]] || return 1
  /bin/rm -f "$2/Payload" "$2/Bom" "$2/Scripts"
}

verify_package() {
  local file="$1" size="$2" expected="$3" folder="$4" actual digest signature
  [[ -f "$file" && ! -L "$file" ]] || return 1
  actual="$(/usr/bin/stat -f '%z' "$file")" || return 1
  [[ "$actual" == "$size" ]] || { print -u2 -- 'Package size mismatch.'; return 1; }
  digest="$(package_digest "$file")" || return 1
  [[ "$digest" == "$expected" ]] || { print -u2 -- 'Catalog digest mismatch.'; return 1; }
  signature="$(package_signature "$file")" || return 1
  if ! print -r -- "$signature" | /usr/bin/awk '
    /^[[:space:]]*Status: signed Apple Software[[:space:]]*$/ { trusted++ }
    /^[[:space:]]*1\. Software Update[[:space:]]*$/ { leaf++ }
    /^[[:space:]]*2\. Apple Software Update Certification Authority[[:space:]]*$/ { intermediate++ }
    /^[[:space:]]*3\. Apple Root CA[[:space:]]*$/ { root++ }
    END {exit !(trusted == 1 && leaf == 1 && intermediate == 1 && root == 1)}'; then
    print -u2 -- 'Unrecognised Apple Software Update signature.'
    return 1
  fi
  /bin/mkdir "$folder" && extract_package_info "$file" "$folder"
}

download_file_id() {
  [[ ! -L "$1" ]] || return 1
  if [[ ! -e "$1" ]]; then
    print -r -- absent
  else
    [[ -f "$1" ]] && /usr/bin/stat -f '%d:%i' "$1"
  fi
}

copy_download() { /bin/cp "$1" "$2"; }

# Use the exact destination. BSD mv can treat a newly appeared directory
# as a container and replace an unrelated file inside it.
replace_file() {
  /usr/bin/osascript -l JavaScript - "$1" "$2" <<'JXA'
ObjC.import('Foundation');
function run(argv) {
    ObjC.bindFunction('rename', ['int', ['char *', 'char *']]);
    if ($.rename(argv[0], argv[1]) !== 0) throw new Error('Could not replace ' + argv[1]);
}
JXA
}

# Keep both generations on the Downloads volume. The EXIT handler uses the
# recorded identities even if a signal arrives immediately after a rename.
save_downloads() {
  local name dest ready backup
  /bin/mkdir "$publish_dir/previous" || return 1
  for name in "${names[@]}"; do
    dest="$target_dir/$name"
    ready="$publish_dir/$name"
    backup="$publish_dir/previous/$name"
    original_ids[$name]="$(download_file_id "$dest")" || {
      print -ru2 -- "Refusing to replace a directory, symbolic link or special file: $dest"
      return 1
    }
    if [[ "${original_ids[$name]}" != absent ]]; then
      /bin/ln "$dest" "$backup" 2>/dev/null ||
        { /bin/cp -p "$dest" "$backup" && /usr/bin/cmp -s "$dest" "$backup"; } || return 1
    fi
    copy_download "$download_dir/$name" "$ready" &&
      /usr/bin/cmp -s "$download_dir/$name" "$ready" || return 1
    saved_ids[$name]="$(download_file_id "$ready")" || return 1
  done

  publishing=1
  for name in "${names[@]}"; do
    dest="$target_dir/$name"
    [[ "$(download_file_id "$dest")" == "${original_ids[$name]}" ]] &&
      replace_file "$publish_dir/$name" "$dest" &&
      [[ "$(download_file_id "$dest")" == "${saved_ids[$name]}" ]] || return 1
  done
  publishing=0
}

restore_downloads() {
  local name dest failed=0
  for name in "${names[@]}"; do
    [[ -f "$publish_dir/$name" ]] && continue
    dest="$target_dir/$name"
    # Never remove another program's replacement while rolling back our save.
    if [[ "$(download_file_id "$dest")" != "${saved_ids[$name]}" ]] ||
       ! /usr/bin/cmp -s "$download_dir/$name" "$dest"; then
      failed=1
    elif [[ "${original_ids[$name]}" == absent ]]; then
      /bin/rm -f "$dest" || failed=1
    else
      replace_file "$publish_dir/previous/$name" "$dest" || failed=1
    fi
  done
  return "$failed"
}

finish_package_run() {
  (( cleanup_done )) && return 0
  trap '' HUP INT TERM
  setopt localoptions
  set +e
  cleanup_done=1
  # Both the staged files and the rollback copies live inside the Downloads lock.
  if (( publishing )) && ! check_package_lock "$lock_dir" "$lock_id"; then
    print -ru2 -- 'Cannot safely restore Downloads. Locate the original lock and its backups.'
  elif (( publishing )) && ! restore_downloads; then
    print -ru2 -- "Could not fully restore Downloads. Keep the recovery files in $publish_dir/previous."
  else
    release_package_lock "$lock_dir" "$lock_id"
  fi
  release_package_lock "$install_lock" "$install_lock_id"
  [[ -z "$work_dir" ]] || /bin/rm -rf "$work_dir"
}

install_pkg() {
  local pkg_path="$1"

  if [[ ! -f "$pkg_path" ]]; then
    echo "Missing package: $pkg_path"
    return 1
  fi

  echo "Installing package:"
  echo "$pkg_path"
  "${INSTALLER_CMD[@]}" -verboseR -pkg "$pkg_path" -target / || return 1
  echo
}

usbmuxd_sleep() { sleep "$1"; }

# Probe the local command vocabulary without accessing a service or using sudo.
usbmuxd_has_command() {
  local usage
  usage="$(LC_ALL=C /bin/launchctl help "$1" 2>&1)" || return 1
  [[ "$usage" == *"launchctl $1 "* ]]
}

usbmuxd_launchctl() { LC_ALL=C "${LAUNCHCTL_CMD[@]}" "$@"; }

# A privileged 'list' selects launchd's system domain. Read only the documented
# PID/status/label columns. An incomplete or ambiguous response is not absence.
usbmuxd_refresh() {
  local observed
  if ! observed="$(usbmuxd_launchctl list | /usr/bin/awk -v label="$usbmux_label" '
    NR == 1 { header = (NF == 3 && $1 == "PID" && $2 == "Status" && $3 == "Label"); next }
    !NF { next }
    # Unrelated labels can contain spaces. The first two columns must be intact.
    NF < 3 || ($1 != "-" && $1 !~ /^[1-9][0-9]*$/) || $2 !~ /^-?[0-9]+$/ { bad = 1; next }
    { rows++ }
    $3 == label {
      if (++matches != 1 || NF != 3 || ($1 != "-" && $1 <= 1)) bad = 1
      pid = $1
    }
    END {
      if (!header || !rows || bad) exit 2
      print (matches ? (pid == "-" ? "idle" : pid) : "missing")
    }')"; then
    discovery_message 'Could not verify the system usbmuxd job. Check administrator access and launchctl output.'
    return 2
  fi
  if [[ "$observed" != "$job_state" ]]; then
    discovery_debug "System job $usbmux_label: $observed"
    job_state="$observed"
  fi
}

usbmuxd_replaced() {
  [[ "$job_state" == <-> && "$job_state" != "$original" ]] || return 1
  if [[ "$original" == <-> ]]; then
    echo "usbmuxd RESTARTED with PID: $job_state"
  else
    echo "usbmuxd STARTED with PID: $job_state"
  fi
  discovery_debug "Confirmed usbmuxd PID $job_state (previous state: $original)."
}

usbmuxd_wait_for_replacement() {
  local attempt
  for attempt in {0..10}; do
    if (( attempt )); then
      usbmuxd_sleep 1 || return 2
    fi
    usbmuxd_refresh || return 2
    usbmuxd_replaced && return 0
  done
  return 1
}

usbmuxd_plist_status() {
  local file="$1" permissions label
  [[ -e "$file" || -L "$file" ]] || return 1
  [[ -f "$file" && ! -L "$file" ]] || return 2
  permissions="$(/usr/bin/stat -f '%u:%Lp' "$file")" || return 2
  [[ "$permissions" == 0:[46][04][04] ]] || return 2
  label="$(/usr/libexec/PlistBuddy -c 'Print :Label' "$file")" || return 2
  [[ "$label" == "$usbmux_label" ]] || return 2
}

usbmuxd_legacy_plist() {
  local file
  for file in /Library/Apple/System/Library/LaunchDaemons/com.apple.usbmuxd.plist \
              /System/Library/LaunchDaemons/com.apple.usbmuxd.plist; do
    if usbmuxd_plist_status "$file"; then
      print -r -- "$file"
      return 0
    elif (( $? != 1 )); then
      return 1
    fi
  done
  return 1
}

usbmuxd_request() {
  discovery_debug "Requesting launchctl $*"
  if ! usbmuxd_launchctl "$@"; then
    discovery_message "launchctl $1 failed. No further service changes will be attempted."
    return 1
  fi
}

restart_mobile_services() {
  local version="$1" usbmux_label=com.apple.usbmuxd target=system/com.apple.usbmuxd
  local job_state='' original plist wait_status legacy=0
  local -a LAUNCHCTL_CMD start_cmd stop_cmd
  [[ "$version" == 10.* ]] && legacy=1
  LAUNCHCTL_CMD=(/bin/launchctl)
  (( EUID == 0 )) || LAUNCHCTL_CMD=(sudo /bin/launchctl)

  discovery_debug "Checking usbmuxd on macOS $version. Legacy fallbacks enabled: $legacy"
  usbmuxd_refresh || return 1
  original="$job_state"
  # Authenticate on the first read, never in the middle of stopping a job.
  (( EUID == 0 )) || LAUNCHCTL_CMD=(sudo -n /bin/launchctl)
  if usbmuxd_has_command kickstart; then
    start_cmd=(kickstart "$target")
  elif (( legacy )) && usbmuxd_has_command start; then
    start_cmd=(start "$usbmux_label")
  else
    discovery_message 'No supported launchctl start command. Leaving usbmuxd unchanged.'
    return 1
  fi
  discovery_debug "Available start command: launchctl ${start_cmd[*]}"

  if [[ "$original" == <-> ]]; then
    if usbmuxd_has_command kill; then
      stop_cmd=(kill SIGTERM "$target")
    elif (( legacy )) && usbmuxd_has_command stop; then
      stop_cmd=(stop "$usbmux_label")
    else
      discovery_message 'No supported graceful stop command. Leaving usbmuxd unchanged.'
      return 1
    fi
    # Avoid terminating an automatic replacement during authentication or probing.
    usbmuxd_refresh || return 1
    usbmuxd_replaced && return 0
    if [[ "$job_state" == "$original" ]]; then
      echo 'Requesting a graceful usbmuxd restart...'
      usbmuxd_request "${stop_cmd[@]}" || return 1
      usbmuxd_wait_for_replacement && return 0
      wait_status=$?
      (( wait_status == 1 )) || return 1
    fi
  fi

  if [[ "$job_state" == missing ]] && (( legacy )) && usbmuxd_has_command load; then
    if ! plist="$(usbmuxd_legacy_plist)"; then
      discovery_message 'No trusted Apple usbmuxd plist was found for legacy recovery.'
      return 1
    fi
    usbmuxd_refresh || return 1
    usbmuxd_replaced && return 0
    if [[ "$job_state" == missing ]]; then
      usbmuxd_request load "$plist" || return 1
      usbmuxd_refresh || return 1
      usbmuxd_replaced && return 0
    fi
  fi
  if [[ "$job_state" == idle ]]; then
    echo 'Starting the registered usbmuxd service...'
    usbmuxd_request "${start_cmd[@]}" || return 1
    usbmuxd_wait_for_replacement && return 0
  fi

  discovery_message "Could not confirm usbmuxd restarted (state: $job_state). No forced restart or unload attempted."
  echo 'When no device operation is active, reconnect the cable or reboot the Mac.'
  return 1
}

# Keep the transaction in the launched process so a signal to the script PID
# reaches it. The outer scope keeps the cleanup state alive for Zsh's EXIT trap.
fetch_ios_pkgs_main() {
  setopt localoptions localtraps
  local work_dir='' target_dir="$HOME/Downloads" download_dir='' publish_dir=''
  local lock_dir='' lock_id='' install_lock='' install_lock_id=''
  local publishing=0 cleanup_done=0
  local -A original_ids saved_ids
  local -a names
  run_ios_package_command "$@"
}

run_ios_package_command() {
  setopt localoptions localtraps
  set -euo pipefail

  local mode=install arg ios_debug=0 ios_log_file=''
  while (( $# )); do
    arg="$1"
    shift
    case "$arg" in
      --debug)
        if (( ios_debug )); then
          print -u2 -- 'Specify --debug only once.'
          return 2
        fi
        ios_debug=1
        if (( $# )) && [[ "$1" != -* ]]; then
          if [[ "${1:l}" != *.(log|txt) ]]; then
            print -u2 -- 'Use a .log or .txt file after --debug.'
            return 2
          fi
          ios_log_file="$1"
          shift
        fi
        ;;
      --dry-run|--download-only|--restart)
        if [[ "$mode" != install ]]; then
          print -u2 -- 'Choose only one of --dry-run, --download-only or --restart.'
          return 2
        fi
        mode="${arg#--}"
        ;;
      -h|--help) usage; return 0 ;;
      *) print -u2 -- "Unknown argument: $arg"; usage >&2; return 2 ;;
    esac
  done

  local PATH=/usr/bin:/bin:/usr/sbin:/sbin
  umask 077
  if [[ -n "$ios_log_file" ]]; then
    open_discovery_log "$ios_log_file" || return 1
    print -ru2 -- "Debug log: $ios_log_file"
  fi
  discovery_debug "Mode $mode, Zsh $ZSH_VERSION"
  local kernel_name macos_name macos_version hardware_architecture catalog_url public_url selection
  local public_keys key public_file work_parent=/private/tmp
  local -a selected catalogs INSTALLER_CMD urls sizes digests roles
  local pkg_name pkg_url size digest index mobile_name apple_kis_url=''
  if ! kernel_name="$(get_kernel_name)" || [[ "$kernel_name" != Darwin ]] || ! macos_name="$(get_macos_name)" ||
     [[ "$macos_name" != (macOS|'Mac OS X'|'Mac OS X Server'|'OS X') ]]; then
    discovery_message 'Could not verify a macOS host.'
    return 1
  fi
  if ! macos_version="$(get_macos_version)" || ! is_valid_product_version "$macos_version"; then
    discovery_message 'Failed to determine a valid macOS product version.'
    return 1
  fi
  if [[ "$macos_version" == 10.[0-9](|.*) ]]; then
    discovery_message 'This script requires OS X 10.10 or later for JavaScript for Automation.'
    return 1
  fi
  if ! hardware_architecture="$(get_hardware_architecture)" ||
     [[ "$hardware_architecture" != arm64 && "$hardware_architecture" != x86_64 ]] ||
     [[ "$hardware_architecture" == arm64 && "$macos_version" == 10.* ]]; then
    discovery_message 'Failed to determine a supported hardware architecture.'
    return 1
  fi
  printf 'macOS version: %s\nHardware architecture: %s\n\n' "$macos_version" "$hardware_architecture"
  discovery_debug "Target $macos_name $macos_version ($hardware_architecture)"

  if ! staging_parent_is_safe "$work_parent"; then
    discovery_message "Cannot verify $work_parent for private package staging or locking."
    return 1
  fi
  # Zsh can stop a nested EXIT handler early once a signal has requested exit.
  # Complete rollback first and let the ordinary EXIT handler skip a repeat.
  trap 'finish_package_run' EXIT
  trap 'finish_package_run; exit 129' HUP
  trap 'finish_package_run; exit 130' INT
  trap 'finish_package_run; exit 143' TERM
  if [[ "$mode" == restart ]]; then
    acquire_package_lock install || return 1
    echo 'Restarting usbmuxd interrupts device connections. No packages will be downloaded or installed.'
    if (( EUID != 0 )); then
      echo 'Service recovery may ask for an administrator password.'
      print_password_visibility_notice
    fi
    restart_mobile_services "$macos_version" || return 1
    return 0
  fi
  work_dir="$(/usr/bin/mktemp -d "$work_parent/fetch-ios-pkgs.XXXXXXXX")" || return 1
  echo 'Checking Apple software catalogs...'
  if catalog_url="$(get_catalog_url)" && [[ -n "$catalog_url" ]]; then
    print -r -- "DeveloperSeed: $catalog_url"
    discovery_debug "Fetching seed.plist from ${catalog_url%%[?#]*}"
    if fetch_apple_file "$catalog_url" "$work_dir/seed.plist"; then
      catalogs+=("$work_dir/seed.plist")
    else
      discovery_message 'Warning: native catalog unavailable.'
    fi
  else
    discovery_message 'Optional seed catalog skipped: no usable native DeveloperSeed URL. Checking public catalogs.'
  fi
  public_keys="$(get_public_catalog_keys "$work_dir" "$macos_version")" || return 1
  for key in "${(@f)public_keys}"; do
    [[ "$key" == (<->|10.<->) ]] || return 1
    public_url="https://swscan.apple.com/content/catalogs/others/index-$key.merged-1.sucatalog"
    public_file="$work_dir/public-$key.plist"
    print -r -- "Production: $public_url"
    discovery_debug "Fetching public-$key.plist from $public_url"
    if fetch_apple_file "$public_url" "$public_file"; then
      catalogs+=("$public_file")
    else
      discovery_message "Warning: production catalog $key unavailable. Catalog coverage may be incomplete."
    fi
  done
  discovery_debug "Catalogs downloaded: ${#catalogs}"
  (( ${#catalogs} )) || { discovery_message 'No Apple catalogs available.'; return 1; }

  selection="$(select_catalog_product "$work_dir" "$macos_version" "$hardware_architecture" "${catalogs[@]}")" || return 1
  selected=("${(@f)selection}")
  (( ${#selected} == 5 || ${#selected} == 6 )) || return 1
  mobile_name="$selected[5]"
  apple_kis_url="${selected[6]:-}"
  discovery_debug "Selected $selected[1] ($selected[2]): CoreTypes.pkg, $mobile_name${apple_kis_url:+, AppleKIS.pkg}"
  [[ -n "$apple_kis_url" ]] || discovery_debug 'AppleKIS is inactive or absent for this target.'
  printf '\nSelected product: %s\nPostDate: %s\n' "$selected[1]" "$selected[2]"
  printf 'CoreTypes URL:\n%s\nMobileDevice URL:\n%s\n' "$selected[3]" "$selected[4]"
  [[ -z "$apple_kis_url" ]] || printf 'AppleKIS URL:\n%s\n' "$apple_kis_url"

  if [[ "$mode" != download-only ]]; then
    echo 'Comparing installed versions with Apple package metadata...'
    check_installed "$work_dir" receipts || return 1
  fi
  if [[ "$mode" == dry-run ]]; then
    echo 'Dry run complete. No packages downloaded or installed; no services restarted.'
    return 0
  fi

  /bin/mkdir -p "$target_dir" || return 1
  acquire_package_lock downloads || return 1
  download_dir="$work_dir/packages"
  /bin/mkdir "$download_dir" || return 1
  roles=(CoreTypes MobileDevice AppleKIS)
  while IFS=$'\t' read -r pkg_name pkg_url size digest; do
    names+=("$pkg_name")
    urls+=("$pkg_url")
    sizes+=("$size")
    digests+=("$digest")
  done < "$work_dir/downloads"
  (( ${#names} == ${#selected} - 3 )) || return 1

  # Download MobileDevice first. Keep the full set private until every file passes.
  for index in 2 1 3; do
    (( index <= ${#names} )) || continue
    pkg_name="$names[$index]"
    printf '\nDownloading URL:\n%s\n' "$urls[$index]"
    if ! fetch_apple_file "$urls[$index]" "$download_dir/$pkg_name" "$sizes[$index]"; then
      print -u2 -- "Package download failed: $pkg_name. No packages were installed."
      return 1
    fi
    if ! verify_package "$download_dir/$pkg_name" "$sizes[$index]" "$digests[$index]" "$work_dir/$roles[$index]"; then
      print -u2 -- "Package verification failed: $pkg_name. No packages were installed."
      return 1
    fi
  done
  read_catalog_data verify "$work_dir" || return 1
  if [[ "$mode" == install ]]; then
    # The target volume is shared by all users. Serialize the final comparison
    # through installation and service recovery, including across home folders.
    acquire_package_lock install || return 1
    check_installed "$work_dir" final-receipts > "$work_dir/final-check" || return 1
  fi
  # The Downloads lock may have moved during a long transfer.
  if ! check_package_lock "$lock_dir" "$lock_id"; then
    lock_dir=''
    return 1
  fi
  publish_dir="$(/usr/bin/mktemp -d "$lock_dir/save.XXXXXXXX")" || return 1
  if ! save_downloads; then
    print -u2 -- 'Failed to save the complete package set. No packages were installed.'
    return 1
  fi
  trap - HUP INT TERM
  printf 'Files saved in: %s\n\n' "$target_dir"
  if [[ "$mode" == download-only ]]; then
    echo 'Download complete. No packages installed; no services restarted.'
    return 0
  fi

  if (( EUID == 0 )); then
    INSTALLER_CMD=(/usr/sbin/installer)
  else
    INSTALLER_CMD=(sudo /usr/sbin/installer)
  fi

  echo 'Installing downloaded packages...'
  echo
  echo 'Normal install mode will install these packages into system locations on /:'
  echo '  CoreTypes.pkg'
  echo "  $mobile_name"
  if [[ -n "$apple_kis_url" ]]; then
    echo '  AppleKIS.pkg'
  fi
  if (( EUID != 0 )); then
    echo 'The installer may ask for an administrator password for these changes.'
    print_password_visibility_notice
  fi
  echo 'After installation, the script will attempt to restart usbmuxd to reload device support.'
  echo
  install_pkg "$download_dir/CoreTypes.pkg" || return 1
  install_pkg "$download_dir/$mobile_name" || return 1
  if [[ -n "$apple_kis_url" ]]; then
    install_pkg "$download_dir/AppleKIS.pkg" || return 1
  fi
  echo 'Install completed successfully.'
  if (( EUID != 0 )); then
    echo 'Restarting usbmuxd to reload device support; service recovery may ask for an administrator password again.'
    print_password_visibility_notice
  else
    echo 'Restarting usbmuxd to reload device support.'
  fi
  if ! restart_mobile_services "$macos_version"; then
    echo 'Mobile device services restart could not be confirmed.'
  fi
  echo 'If the device does not reappear, unlock it and reconnect its cable.'
  echo 'Done.'
}

# Allow offline tests to source the helpers without downloads or privileged work.
if [[ "$ZSH_EVAL_CONTEXT" == toplevel ]]; then
  fetch_ios_pkgs_main "$@"
fi
