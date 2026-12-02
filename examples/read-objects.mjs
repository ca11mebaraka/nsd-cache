const entity = process.env.NAUMEN_CACHE_ENTITY ?? 'requests';
const token = process.env.NAUMEN_CACHE_TOKEN;
if (!token) throw new Error('Set NAUMEN_CACHE_TOKEN in the current process');
const url = new URL(`http://127.0.0.1:8876/api/v1/entities/${encodeURIComponent(entity)}/objects`);
url.searchParams.set('limit', '50');
const result = await fetch(url, {
  headers: { Authorization: `Bearer ${token}` },
  redirect: 'error',
  signal: AbortSignal.timeout(10_000),
});
if (!result.ok) throw new Error(`Local API responded with ${result.status}`);
console.log(JSON.stringify(await result.json(), null, 2));
