const { defineConfig } = require('@playwright/test');
const fs = require('node:fs');
const source = process.env.FORKCAST_DEMO_ACCESS_FILE;
if (!source) throw new Error('Set FORKCAST_DEMO_ACCESS_FILE to the private access.json of an explicitly running sample demo.');
const access = JSON.parse(fs.readFileSync(source, 'utf8'));
const url = new URL(access.url);
if (url.protocol !== 'https:' || !/^[a-z0-9-]+\.trycloudflare\.com$/.test(url.hostname) || url.username || url.password || url.port || url.search || url.hash) throw new Error('Only the assigned temporary HTTPS classroom demo is accepted.');
if (access.username !== 'demo' || typeof access.access_code !== 'string' || !access.access_code) throw new Error('Invalid private demo access file.');
const pin = process.env.FORKCAST_DEMO_RESOLVED_IPV4;
if (pin) {
  const net = require('node:net'); const octets = pin.split('.').map(Number);
  if (net.isIP(pin) !== 4 || [0,10,127].includes(octets[0]) || (octets[0] === 169 && octets[1] === 254) || (octets[0] === 172 && octets[1] >= 16 && octets[1] <= 31) || (octets[0] === 192 && octets[1] === 168) || octets[0] >= 224) throw new Error('Only an independently resolved public IPv4 test destination is accepted.');
  // Test-process-only DNS workaround. Real HTTPS, Host/SNI and certificate
  // verification stay unchanged; no responses, credentials or TLS are mocked.
  // Include Playwright's separate API driver, not just the config process.
  process.env.FORKCAST_DEMO_TEST_HOST = url.hostname;
  const preload = require('node:path').join(__dirname, 'tests/demo/dns-preload.js');
  if (!(process.env.NODE_OPTIONS || '').includes(preload)) process.env.NODE_OPTIONS = `${process.env.NODE_OPTIONS || ''} --require ${JSON.stringify(preload)}`.trim();
  require(preload);
}
module.exports = defineConfig({
  testDir: './tests/demo', testMatch: '*.cjs', workers: 1, timeout: 120000,
  use: { baseURL: url.origin, channel: 'chrome', launchOptions: pin ? { args: [`--host-resolver-rules=MAP ${url.hostname} ${pin}`] } : {}, httpCredentials: { username: access.username, password: access.access_code }, trace: 'off', screenshot: 'off', video: 'off' },
});
