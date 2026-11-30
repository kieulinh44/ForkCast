// Test-only preload for Playwright's separate Node driver process.
// Original hostname, HTTPS SNI and certificate verification remain unchanged.
const host = process.env.FORKCAST_DEMO_TEST_HOST;
const pin = process.env.FORKCAST_DEMO_RESOLVED_IPV4;
if (host && pin) {
  const dns = require('node:dns');
  const net = require('node:net');
  const octets = pin.split('.').map(Number);
  if (!/^[a-z0-9-]+\.trycloudflare\.com$/.test(host) || net.isIP(pin) !== 4 || [0,10,127].includes(octets[0]) || (octets[0] === 169 && octets[1] === 254) || (octets[0] === 172 && octets[1] >= 16 && octets[1] <= 31) || (octets[0] === 192 && octets[1] === 168) || octets[0] >= 224) throw new Error('Invalid test-only demo DNS destination.');
  const originalPromise = dns.promises.lookup;
  dns.promises.lookup = async function(hostname, options = {}) {
    if (hostname !== host) return originalPromise.apply(this, arguments);
    if (options.family === 6) {
      if (options.all) return [];
      const error = new Error('No IPv6 test destination'); error.code = 'ENOTFOUND'; throw error;
    }
    const address = { address: pin, family: 4 };
    return options.all ? [address] : address;
  };
  const original = dns.lookup;
  dns.lookup = function(hostname, options, callback) {
    if (hostname !== host) return original.apply(this, arguments);
    if (typeof options === 'function') { callback = options; options = {}; }
    queueMicrotask(() => options?.all ? callback(null, [{ address: pin, family: 4 }]) : callback(null, pin, 4));
  };
}
