'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { REQUIRED_WORKFLOWS, ciIsGreen, deployHook, runDeployment } = require('./render-deploy');

const SHA = 'a'.repeat(40);
const SECRET = 'https://api.render.com/deploy/srv-example?key=private-example';
function greenRuns() {
  return REQUIRED_WORKFLOWS.map((path, id) => ({ id: id + 1, run_attempt: 1, path,
    head_sha: SHA, head_branch: 'main', event: 'push', status: 'completed', conclusion: 'success' }));
}

function fixture() {
  const state = { runs: greenRuns(), head: SHA, deployments: [], statuses: [], calls: [],
    issues: [], createdIssues: [], errors: [], messages: [], statusWrites: [], time: 0,
    health: [{ status: 'ok', commit: SHA }], hookStatus: 200 };
  const actions = { listWorkflowRunsForRepo: () => {} };
  const issues = { listForRepo: () => {}, create: async issue => { state.createdIssues.push(issue); } };
  const repos = {
    getBranch: async () => ({ data: { commit: { sha: state.head } } }),
    listDeployments: () => {},
    listDeploymentStatuses: async () => ({ data: state.statuses }),
    createDeployment: async options => { state.createdDeployment = options; return { data: { id: 12 } }; },
    createDeploymentStatus: async options => { state.statusWrites.push(options); },
  };
  const github = { rest: { actions, repos, issues }, paginate: async method => {
    if (method === actions.listWorkflowRunsForRepo) return state.runs;
    if (method === repos.listDeployments) return state.deployments;
    if (method === issues.listForRepo) return state.issues;
    throw new Error('Unexpected API request');
  } };
  const options = { github, context: { repo: { owner: 'team', repo: 'hub' }, runId: 99,
    payload: { workflow_run: { head_sha: SHA, head_branch: 'main', event: 'push',
      head_repository: { full_name: 'team/hub' } } } },
  core: { info: message => state.messages.push(message), warning: message => state.messages.push(message),
    setFailed: message => state.errors.push(message) }, env: { RENDER_DEPLOY_HOOK_URL: SECRET },
  fetchImpl: async (url, init) => {
    state.calls.push({ url: String(url), init });
    if (init.method === 'POST') {
      if (state.hookError) throw new Error(SECRET);
      return { status: state.hookStatus };
    }
    if (state.healthError) throw new Error('Temporary cold start');
    const body = state.health.length > 1 ? state.health.shift() : state.health[0];
    return { ok: !state.healthHttpError, json: async () => body };
  }, sleep: async ms => { state.time += ms; }, now: () => state.time, timeoutMs: 30000 };
  return { state, options };
}

test('requires all four completed successes from the same main push', () => {
  assert.equal(ciIsGreen(greenRuns(), SHA), true);
  assert.equal(ciIsGreen(greenRuns().slice(1), SHA), false);
  for (const change of [{ conclusion: 'failure' }, { conclusion: 'cancelled' },
    { status: 'in_progress' }, { head_sha: 'b'.repeat(40) }, { head_branch: 'trunk' }, { event: 'pull_request' }]) {
    const runs = greenRuns();
    Object.assign(runs[0], change);
    assert.equal(ciIsGreen(runs, SHA), false);
  }
});

test('three green workflows cannot deploy while Selenium is absent, pending or red', async () => {
  const path = '.github/workflows/CI_selenium.yml';
  const threeGreen = greenRuns().filter(run => run.path !== path);
  for (const selenium of [null, { status: 'in_progress', conclusion: null },
    { status: 'completed', conclusion: 'failure' }, { status: 'completed', conclusion: 'cancelled' }]) {
    const { state, options } = fixture();
    state.runs = [...threeGreen];
    if (selenium) state.runs.push({ ...threeGreen[0], id: 100, path, ...selenium });
    assert.equal(await runDeployment(options), 'skipped');
    assert.equal(state.calls.length, 0);
    assert.equal(state.createdDeployment, undefined);
  }
});

test('a later failed or pending run overrides an earlier green run', () => {
  for (const change of [{ id: 100, conclusion: 'failure' }, { run_attempt: 2, status: 'in_progress' }]) {
    const runs = greenRuns();
    runs.push({ ...runs[0], ...change });
    assert.equal(ciIsGreen(runs, SHA), false);
  }
});

test('hook pins the exact tested commit and rejects non-Render URLs', () => {
  assert.equal(deployHook(SECRET, SHA).searchParams.get('ref'), SHA);
  for (const secret of [undefined, 'http://api.render.com/deploy/srv-a?key=x',
    'https://other.example/deploy/srv-a?key=x', 'https://api.render.com/deploy/srv-a',
    'https://user:pass@api.render.com/deploy/srv-a?key=x']) {
    assert.throws(() => deployHook(secret, SHA), /ausente o inválido/);
  }
});

test('red or incomplete CI never calls Render or creates an incident', async () => {
  for (const runs of [greenRuns().slice(1), greenRuns().map(run => ({ ...run, conclusion: 'failure' }))]) {
    const { state, options } = fixture();
    state.runs = runs;
    assert.equal(await runDeployment(options), 'skipped');
    assert.equal(state.calls.length, 0);
    assert.equal(state.createdIssues.length, 0);
  }
});

test('events from forks, non-main branches and non-push events never access secrets', async () => {
  for (const change of [{ head_branch: 'trunk' }, { event: 'pull_request' },
    { head_repository: { full_name: 'fork/hub' } }, { head_sha: 'invalid' }]) {
    const { state, options } = fixture();
    Object.assign(options.context.payload.workflow_run, change);
    options.github.paginate = () => { throw new Error('Must not query GitHub'); };
    assert.equal(await runDeployment(options), 'skipped');
    assert.equal(state.calls.length, 0);
  }
});

test('obsolete main commit never deploys', async () => {
  const { state, options } = fixture();
  state.head = 'b'.repeat(40);
  assert.equal(await runDeployment(options), 'skipped');
  assert.equal(state.calls.length, 0);
});

test('duplicate completion events cannot deploy a successful or running SHA twice', async () => {
  for (const statuses of [[], ...['success', 'in_progress', 'pending', 'queued'].map(state => [{ state }])]) {
    const { state, options } = fixture();
    state.deployments = [{ id: 12 }];
    state.statuses = statuses;
    assert.equal(await runDeployment(options), 'skipped');
    assert.equal(state.calls.length, 0);
  }
});

test('200 and queued 202 hooks both require the actual new SHA to become healthy', async () => {
  for (const hookStatus of [200, 202]) {
    const { state, options } = fixture();
    state.hookStatus = hookStatus;
    state.health = [{ status: 'ok', commit: 'old-version' }, { status: 'ok', commit: SHA }];
    assert.equal(await runDeployment(options), 'success');
    assert.equal(state.calls.length, 3);
    assert.equal(state.time, 10000);
    assert.equal(new URL(state.calls[0].url).searchParams.get('ref'), SHA);
    assert.equal(state.calls[0].init.redirect, 'error');
    assert.equal(state.calls[1].init.method, undefined);
    assert.equal(state.createdDeployment.ref, SHA);
    assert.deepEqual(state.createdDeployment.required_contexts, []);
    assert.equal(state.createdDeployment.auto_merge, false);
    assert.deepEqual(state.statusWrites.map(status => status.state), ['in_progress', 'success']);
    assert.equal(state.createdIssues.length, 0);
  }
});

test('old HTTP 200, SQL failure, invalid JSON and network failures time out into a labeled issue', async () => {
  for (const change of [{ health: [{ status: 'ok', commit: 'old' }] },
    { health: [{ status: 'unavailable', commit: SHA }] }, { health: [null] },
    { healthHttpError: true }, { healthError: true }]) {
    const { state, options } = fixture();
    Object.assign(state, change);
    assert.equal(await runDeployment(options), 'failure');
    assert.equal(state.time, 30000);
    assert.deepEqual(state.createdIssues[0].labels, ['tipo: bug', 'prioridad: alta']);
    assert.ok(state.createdIssues[0].body.includes(SHA));
    assert.equal(state.statusWrites.at(-1).state, 'failure');
    assert.equal(state.errors.length, 1);
  }
});

test('failed deployments can be retried after correction', async () => {
  const { state, options } = fixture();
  state.deployments = [{ id: 10 }];
  state.statuses = [{ state: 'failure' }];
  assert.equal(await runDeployment(options), 'success');
});

test('hook errors and missing secrets never disclose the secret in logs or incidents', async () => {
  for (const change of ['missing', 'network', 'rejected']) {
    const { state, options } = fixture();
    if (change === 'missing') options.env = {};
    if (change === 'network') state.hookError = true;
    if (change === 'rejected') state.hookStatus = 403;
    assert.equal(await runDeployment(options), 'failure');
    assert.equal(state.createdIssues.length, 1);
    const output = JSON.stringify([state.errors, state.messages, state.createdIssues]);
    assert.equal(output.includes('private-example'), false);
    assert.equal(output.includes('api.render.com/deploy'), false);
  }
});

test('repeated failures reuse the existing open incident', async () => {
  const { state, options } = fixture();
  state.hookStatus = 500;
  state.issues = [{ title: `Fallo de despliegue Render (${SHA.slice(0, 7)})` }];
  assert.equal(await runDeployment(options), 'failure');
  assert.equal(state.createdIssues.length, 0);
});

test('issue API failure still fails the job without printing API errors', async () => {
  const { state, options } = fixture();
  state.hookError = true;
  options.github.rest.issues.create = async () => { throw new Error(SECRET); };
  assert.equal(await runDeployment(options), 'failure');
  assert.equal(state.errors.length, 1);
  assert.equal(JSON.stringify(state.messages).includes('private-example'), false);
});
