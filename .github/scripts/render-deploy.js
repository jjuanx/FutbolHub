'use strict';

const REQUIRED_WORKFLOWS = [
  '.github/workflows/CI_commits.yml',
  '.github/workflows/CI_lint.yml',
  '.github/workflows/CI_pytest.yml',
  '.github/workflows/CI_selenium.yml',
];
const HEALTH_URL = 'https://futbolhub.onrender.com/health';
const ENVIRONMENT = 'render-production';

function ciIsGreen(runs, sha) {
  return REQUIRED_WORKFLOWS.every(path => {
    const latest = runs
      .filter(run => run.head_sha === sha && run.head_branch === 'main' &&
        run.event === 'push' && run.path?.split('@')[0] === path)
      .sort((a, b) => b.id - a.id || b.run_attempt - a.run_attempt)[0];
    return latest?.status === 'completed' && latest.conclusion === 'success';
  });
}

function deployHook(secret, sha) {
  let url;
  try { url = new URL(secret); } catch { throw new Error('Deploy Hook ausente o inválido.'); }
  if (url.protocol !== 'https:' || url.hostname !== 'api.render.com' ||
      url.port || url.username || url.password || !/^\/deploy\/srv-[\w-]+$/.test(url.pathname) ||
      !url.searchParams.get('key')) {
    throw new Error('Deploy Hook ausente o inválido.');
  }
  url.searchParams.set('ref', sha);
  return url;
}

async function waitForHealth({ fetchImpl, sha, sleep, now, timeoutMs }) {
  const deadline = now() + timeoutMs;
  while (now() < deadline) {
    try {
      const response = await fetchImpl(HEALTH_URL, {
        redirect: 'error', signal: AbortSignal.timeout(10000),
        headers: { 'Cache-Control': 'no-cache' },
      });
      if (response.ok) {
        const body = await response.json();
        if (body.status === 'ok' && body.commit === sha) return;
      }
    } catch { /* Cold starts, build errors and old revisions are retried to the deadline. */ }
    await sleep(10000);
  }
  throw new Error('Render no confirmó SQL disponible y el SHA esperado en 15 minutos.');
}

async function runDeployment({ github, context, core, env,
  fetchImpl = globalThis.fetch, sleep = ms => new Promise(resolve => setTimeout(resolve, ms)),
  now = Date.now, timeoutMs = 15 * 60 * 1000 }) {
  const { owner, repo } = context.repo;
  const run = context.payload.workflow_run;
  const sha = run?.head_sha;
  const source = run?.head_repository?.full_name;
  if (run?.event !== 'push' || run.head_branch !== 'main' ||
      source !== `${owner}/${repo}` || !/^[a-f0-9]{40}$/.test(sha || '')) {
    core.info('Evento ajeno a un push de main; no se despliega.');
    return 'skipped';
  }
  let deploymentId;
  let stage = 'consulta de los CI y del estado de main';
  const logUrl = `https://github.com/${owner}/${repo}/actions/runs/${context.runId}`;
  try {
    const runs = await github.paginate(github.rest.actions.listWorkflowRunsForRepo,
      { owner, repo, branch: 'main', event: 'push', head_sha: sha, per_page: 100 });
    if (!ciIsGreen(runs, sha)) {
      core.info('Los CI obligatorios del mismo SHA aún no están en verde; no se despliega.');
      return 'skipped';
    }
    const branch = await github.rest.repos.getBranch({ owner, repo, branch: 'main' });
    if (branch.data.commit.sha !== sha) {
      core.info('main ya avanzó; se omite la revisión antigua.');
      return 'skipped';
    }
    const deployments = await github.paginate(github.rest.repos.listDeployments,
      { owner, repo, sha, environment: ENVIRONMENT, task: 'deploy', per_page: 100 });
    for (const deployment of deployments) {
      const statuses = await github.rest.repos.listDeploymentStatuses(
        { owner, repo, deployment_id: deployment.id, per_page: 1 });
      // An interrupted job may have sent the hook. Do not silently deploy twice.
      if (!statuses.data.length || ['pending', 'queued', 'in_progress', 'success'].includes(statuses.data[0].state)) {
        core.info('Este SHA ya tiene un despliegue confirmado o en curso; no se duplica.');
        return 'skipped';
      }
    }
    stage = 'validación del secreto RENDER_DEPLOY_HOOK_URL';
    const hook = deployHook(env.RENDER_DEPLOY_HOOK_URL, sha);
    stage = 'registro del despliegue en GitHub';
    const deployment = await github.rest.repos.createDeployment({ owner, repo,
      ref: sha, environment: ENVIRONMENT, task: 'deploy', auto_merge: false,
      required_contexts: [], production_environment: true,
      description: 'Render: todos los CI del mismo SHA de main en verde',
    });
    deploymentId = deployment.data.id;
    await github.rest.repos.createDeploymentStatus({ owner, repo, deployment_id: deploymentId,
      state: 'in_progress', log_url: logUrl });
    let response;
    stage = 'envío del Deploy Hook a Render';
    try {
      response = await fetchImpl(hook, { method: 'POST', redirect: 'error', signal: AbortSignal.timeout(10000) });
    } catch { throw new Error('No se pudo enviar el Deploy Hook a Render.'); }
    if (![200, 202].includes(response.status)) throw new Error('Render rechazó el Deploy Hook.');
    stage = 'espera de /health con SQL disponible y el SHA esperado';
    await waitForHealth({ fetchImpl, sha, sleep, now, timeoutMs });
    stage = 'registro del éxito en GitHub';
    await github.rest.repos.createDeploymentStatus({ owner, repo, deployment_id: deploymentId,
      state: 'success', log_url: logUrl, environment_url: 'https://futbolhub.onrender.com',
      description: 'HTTP 200, SQL disponible y SHA desplegado confirmado',
    });
    core.info(`Despliegue verificado: ${sha}`);
    return 'success';
  } catch {
    // Never log a thrown fetch/API error: it can contain the secret hook URL.
    if (deploymentId) {
      try {
        await github.rest.repos.createDeploymentStatus({ owner, repo, deployment_id: deploymentId,
          state: 'failure', log_url: logUrl, description: 'No se pudo confirmar el despliegue esperado',
        });
      } catch { core.warning('No se pudo actualizar el estado del despliegue en GitHub.'); }
    }
    const title = `Fallo de despliegue Render (${sha.slice(0, 7)})`;
    try {
      const issues = await github.paginate(github.rest.issues.listForRepo,
        { owner, repo, state: 'open', labels: 'tipo: bug,prioridad: alta', per_page: 100 });
      if (!issues.some(issue => !issue.pull_request && issue.title === title)) {
        await github.rest.issues.create({ owner, repo, title,
          labels: ['tipo: bug', 'prioridad: alta'],
          body: `No se pudo confirmar el despliegue continuo de main en Render.\n\n` +
            `- Commit: ${sha}\n- Ejecución: ${logUrl}\n` +
            `- Etapa que falló: ${stage}\n` +
            `- Comprobación: HTTP 200, SQL disponible y SHA exacto en /health.\n\n` +
            `Revisar el secreto, los eventos y los logs de Render (construcción, migraciones y arranque). ` +
            `No publicar credenciales ni el Deploy Hook. Tras corregirlo, reejecutar este workflow.`,
        });
      }
    } catch { core.warning('No se pudo abrir la incidencia automática; revisar permisos y etiquetas.'); }
    core.setFailed(`Despliegue Render sin confirmar (${stage}). Revisar la incidencia y el panel de Render.`);
    return 'failure';
  }
}

module.exports = { REQUIRED_WORKFLOWS, ciIsGreen, deployHook, waitForHealth, runDeployment };
