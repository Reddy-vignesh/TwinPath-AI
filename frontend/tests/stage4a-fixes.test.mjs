import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const testsDir = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(testsDir, '..');
const srcRoot = path.join(frontendRoot, 'src');

function readSrc(relPath) {
  return fs.readFileSync(path.join(srcRoot, relPath), 'utf8');
}

function walkTsFiles(dir) {
  const results = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walkTsFiles(full));
    } else if (entry.isFile() && /\.(ts|tsx)$/.test(entry.name)) {
      results.push(full);
    }
  }
  return results;
}

// ── Fix A Regression Checks ─────────────────────────────────────────────────

test('Fix A: Profile.tsx must not embed hardcoded legacy string IDs 1..46 or prefer fake IDs over backend UUIDs', () => {
  const profileSrc = readSrc('pages/Profile.tsx');
  assert.equal(
    profileSrc.includes('MASTER_SKILLS_CATALOG'),
    false,
    'Profile.tsx still embeds hardcoded MASTER_SKILLS_CATALOG with non-UUID IDs "1".."46"'
  );
  assert.equal(
    /id:\s*'1'\s*,\s*name:\s*'Python'/.test(profileSrc),
    false,
    'Profile.tsx still defines legacy id: "1" for Python'
  );
});

test('Fix A: profileStore loads full catalog, surfaces errors, and blocks non-UUID skill_id values', async () => {
  const { createRequire } = await import('node:module');
  const { pathToFileURL } = await import('node:url');
  const require = createRequire(import.meta.url);
  const toUrl = s => 'data:text/javascript;base64,' + Buffer.from(s).toString('base64');
  const transpile = f => ts.transpileModule(fs.readFileSync(f, 'utf8'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
  }).outputText;

  const sessionURL = toUrl(transpile(path.join(srcRoot, 'stores/sessionState.ts')));
  const clientURL = toUrl('export const apiClient = globalThis.__stage4aClient;');
  let lastGet = null;
  let lastPost = null;
  const requests = [];
  globalThis.__stage4aClient = {
    get: async (url, cfg) => {
      lastGet = { url, cfg };
      requests.push({ url, cfg });
      const offset = cfg?.params?.offset ?? 0;
      if (offset === 0 && cfg?.params?.limit === 500) {
        const batch = Array.from({ length: 500 }, (_, i) => ({
          id: i === 0 ? '28632038-2a5b-4ac4-898b-423148820b42' : `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`,
          name: i === 0 ? 'Python' : `Skill-${String(i).padStart(3, '0')}`,
          category: 'programming',
        }));
        return { data: { data: batch } };
      }
      return {
        data: {
          data: [{ id: '00000000-0000-4000-8000-000000000501', name: 'TailSkill-501', category: 'programming' }],
        },
      };
    },
    post: async (url, body) => {
      lastPost = { url, body };
      return { data: { data: { id: 'us-1', skill: { id: body.skill_id, name: 'Python', category: 'programming' }, proficiency_level: body.proficiency_level } } };
    },
  };

  const compiled = transpile(path.join(srcRoot, 'stores/profileStore.ts'))
    .replaceAll("'./sessionState'", JSON.stringify(sessionURL))
    .replaceAll("'../api/client'", JSON.stringify(clientURL))
    .replaceAll("'zustand'", JSON.stringify(pathToFileURL(require.resolve('zustand')).href));
  const { useProfileStore } = await import(toUrl(compiled));

  await useProfileStore.getState().fetchFullSkillCatalog();
  assert.equal(lastGet.url, '/skills/catalog');
  assert.equal(requests.length, 2);
  assert.equal(requests[0].cfg.params.offset, 0);
  assert.equal(requests[1].cfg.params.offset, 500);
  assert.equal(useProfileStore.getState().skillCatalog.length, 501);
  assert.equal(useProfileStore.getState().catalogError, null);

  await assert.rejects(
    () => useProfileStore.getState().addSkill('1', 6),
    /Invalid catalog skill identifier/
  );
  assert.equal(lastPost, null);

  await useProfileStore.getState().addSkill('28632038-2a5b-4ac4-898b-423148820b42', 8);
  assert.equal(lastPost.body.skill_id, '28632038-2a5b-4ac4-898b-423148820b42');
  assert.equal(useProfileStore.getState().skills.length, 1);

  globalThis.__stage4aClient.get = async () => {
    throw new Error('Network down');
  };
  await useProfileStore.getState().fetchFullSkillCatalog();
  assert.equal(useProfileStore.getState().catalogError, 'Unable to load skill catalog.');
});

// ── Fix B Regression Checks ─────────────────────────────────────────────────

test('Fix B: Centralized currency module converts USD to INR LPA using dated formula and handles invalid inputs', async () => {
  const currencyPath = path.join(srcRoot, 'utils/currency.ts');
  assert.equal(
    fs.existsSync(currencyPath),
    true,
    'Missing centralized currency utility at frontend/src/utils/currency.ts'
  );

  const raw = fs.readFileSync(currencyPath, 'utf8');
  const { outputText } = ts.transpileModule(raw, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  });
  const mod = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

  assert.equal(typeof mod.convertUsdAnnualToInrLpa, 'function');
  assert.equal(typeof mod.formatUsdAsInrLpa, 'function');
  assert.ok(mod.USD_TO_INR_RATE.ratePerUsd > 0);
  assert.ok(mod.USD_TO_INR_RATE.date.length >= 10);
  assert.equal(mod.USD_TO_INR_RATE.sourceUrl, 'https://www.federalreserve.gov/releases/h10/');
  assert.ok(mod.USD_TO_INR_RATE.refreshPolicy.length > 20);

  // Formula verification: INR LPA = USD annual * INR_per_USD / 100000
  const expectedLpa120k = (120000 * mod.USD_TO_INR_RATE.ratePerUsd) / 100000;
  const actual120k = mod.convertUsdAnnualToInrLpa(120000);
  assert.ok(Math.abs(actual120k - expectedLpa120k) < 1e-6);

  // Invalid / zero / negative / missing rate must return null / unavailable rather than fabricating
  assert.equal(mod.convertUsdAnnualToInrLpa(0), null);
  assert.equal(mod.convertUsdAnnualToInrLpa(null), null);
  assert.equal(mod.convertUsdAnnualToInrLpa(-100), null);
  assert.equal(mod.convertUsdAnnualToInrLpa(120000, 0), null);
  assert.equal(mod.convertUsdAnnualToInrLpa(120000, Number.NaN), null);
  assert.match(mod.formatUsdAsInrLpa(null), /unavailable/i);
  assert.match(mod.formatUsdAsInrLpa(120000), /^₹[\d.]+ LPA$/);
});

test('Fix B: No component divides USD salary by 10000 or renders primary USD salary text instead of INR', () => {
  const careerExplorer = readSrc('pages/CareerExplorer.tsx');
  const recommendations = readSrc('pages/Recommendations.tsx');
  const salaryPredictions = readSrc('pages/SalaryPredictions.tsx');
  const dashboard = readSrc('pages/Dashboard.tsx');

  assert.match(dashboard, /baseline_salary_inr_lpa:\s*formatUsdAsInrLpa/);
  assert.doesNotMatch(dashboard, /salary\w*_usd\s*:/i, 'Report must only export INR salary values');
  assert.equal(careerExplorer.includes('/ 10000'), false, 'CareerExplorer still uses invalid / 10000 USD->INR math');
  assert.equal(recommendations.includes('/ 10000'), false, 'Recommendations still uses invalid / 10000 USD->INR math');
  assert.equal(
    salaryPredictions.includes('Salary estimates (USD / year)'),
    false,
    'SalaryPredictions heading still declares USD instead of INR'
  );
  assert.equal(
    salaryPredictions.includes('₹') || salaryPredictions.includes('LPA'),
    true,
    'SalaryPredictions must display INR / LPA'
  );
  assert.equal(
    dashboard.includes('Annual USD catalog estimates'),
    false,
    'Dashboard still displays legacy Annual USD label instead of INR conversion + provenance note'
  );
});

// ── Fix C Regression Checks ─────────────────────────────────────────────────

test('Fix C: No fabricated percentages, fake benchmarks, or unimplemented verification claims in frontend/src', () => {
  const forbiddenClaims = [
    '95% vector accuracy',
    'Monte Carlo Sandbox Ready',
    'Live Indian tech CTC benchmarks updated',
    '+14.2% salary trajectory gain',
    'boost match index by ~3%',
    'Verifies technical skills, projects, and coding frequency',
    'Extracts professional tenure, certifications, and career trajectories',
    'High Vector Accuracy',
    'neural matching algorithms',
    'university choices',
    'probabilistic career trajectories',
    'U.S. USD',
  ];

  const allFiles = walkTsFiles(srcRoot);
  for (const filePath of allFiles) {
    const content = fs.readFileSync(filePath, 'utf8');
    const rel = path.relative(srcRoot, filePath);
    for (const claim of forbiddenClaims) {
      assert.equal(
        content.includes(claim),
        false,
        `Unsupported claim "${claim}" still present in ${rel}`
      );
    }
  }
});
