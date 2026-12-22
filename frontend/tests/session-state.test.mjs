import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import ts from 'typescript';

// Run the actual store code with only the network boundary replaced.
const require = createRequire(import.meta.url);
const moduleURL = source => 'data:text/javascript;base64,' + Buffer.from(source).toString('base64');
const compile = file => ts.transpileModule(readFileSync(new URL(file, import.meta.url), 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
}).outputText;
const sessionURL = moduleURL(compile('../src/stores/sessionState.ts'));
const clientURL = moduleURL('export const apiClient = globalThis.__testClient;');
globalThis.__testClient = {};
const session = await import(sessionURL);
async function store(file) {
  return import(moduleURL(compile(file)
    .replaceAll("'./sessionState'", JSON.stringify(sessionURL))
    .replaceAll("'../api/client'", JSON.stringify(clientURL))
    .replaceAll("'zustand'", JSON.stringify(pathToFileURL(require.resolve('zustand')).href))));
}
const { useProfileStore } = await store('../src/stores/profileStore.ts');
const { useTwinStore } = await store('../src/stores/twinStore.ts');
const client = globalThis.__testClient;
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};

test('session reset clears cached data and ignores a late profile response', async () => {
  session.resetSessionData();
  useTwinStore.setState({ recommendations: [{career_id: 'old'}], salaryPredictions: [{career_id: 'old'}] });
  const pending = deferred();
  client.get = () => pending.promise;
  const request = useProfileStore.getState().fetchProfile();
  session.resetSessionData();
  pending.resolve({data: {data: {id: 'previous-account'}}});
  await request;
  assert.equal(useProfileStore.getState().profile, null);
  assert.deepEqual(useTwinStore.getState().recommendations, []);
  assert.deepEqual(useTwinStore.getState().salaryPredictions, []);
});

test('late request completion cannot overwrite the next session loading state', async () => {
  session.resetSessionData();
  const old = deferred();
  client.post = () => old.promise;
  const first = useTwinStore.getState().fetchRecommendations();
  session.resetSessionData();
  const current = deferred();
  client.post = () => current.promise;
  const second = useTwinStore.getState().fetchRecommendations();
  old.resolve({data: {data: {recommendations: [{career_id: 'old'}]}}});
  await first;
  assert.equal(useTwinStore.getState().isLoadingRecs, true);
  assert.deepEqual(useTwinStore.getState().recommendations, []);
  current.resolve({data: {data: {recommendations: [{career_id: 'new'}]}}});
  await second;
  assert.equal(useTwinStore.getState().recommendations[0].career_id, 'new');
});

test('simulation uses full recommendation details', async () => {
  session.resetSessionData();
  const full = {career_id: 'career', career: {title: 'Developer'}, skill_gap: {match_score: .5}};
  client.post = async () => ({data: {data: {simulated: {recommendations: [full]}, impact: {summary: {careers_improved: 1}}}}});
  await useTwinStore.getState().runSimulation([]);
  assert.equal(useTwinStore.getState().simulatedRecommendations[0].skill_gap.match_score, .5);
});

test('resume batch stops after account change during an in-flight write', async () => {
  const { saveResumeSkills } = await store('../src/stores/resumeSkills.ts');
  const first = deferred();
  const requests = [];
  client.post = async (_, body) => {
    requests.push(body.skill_id);
    return first.promise;
  };
  const pending = saveResumeSkills(['a', 'b'].map(skill_id => ({ skill_id, name: skill_id, level: '6' })));
  session.resetSessionData();
  first.reject(new Error('Session changed'));
  assert.equal(await pending, null);
  assert.deepEqual(requests, ['a']);
});
