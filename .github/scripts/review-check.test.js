// Tests of review-check.js (CI_issue_closed.yml). Run: node --test .github/scripts/review-check.test.js
const test = require('node:test');
const assert = require('node:assert/strict');

const { checkReview, MESSAGES } = require('./review-check.js');

const RESPONSABLE = 'jjuanx';
const REVISOR = 'nicopm0905';
// Reviews in these tests are dated 2026-11-27; the fixes come after them.
const AFTER = { authored: '2026-12-01T09:00:00Z', committed: '2026-12-01T09:00:00Z' };
const BEFORE = { authored: '2026-11-20T09:00:00Z', committed: '2026-11-20T09:00:00Z' };
const REBASED = { authored: '2026-11-20T09:00:00Z', committed: '2026-12-01T09:00:00Z' };
const COMMITS = new Map([
  ['7281754', AFTER],
  ['7281754abcdef0123456789abcdef0123456789', AFTER],
  ['1111111', BEFORE],
  ['2222222', REBASED],
]);

const issue = {
  body: '## Seguimiento\n| | |\n|---|---|\n| **Responsable** | @jjuanx |\n| **Revisor sugerido** | @Nicopm0905 |\n',
  assignees: [{ login: RESPONSABLE }, { login: REVISOR }],
};

let minute = 0;
function comment(author, body, type = 'User') {
  minute += 1;
  return { user: { login: author, type }, body, created_at: new Date(Date.UTC(2026, 10, 27, 10, minute)).toISOString() };
}

const CHECKLIST = [
  'Legibilidad y estilo (flake8, black, isort)',
  'Pruebas incluidas, con markers correctos y casos límite',
  'Código nuevo ejercitado (revisado con `rosemary coverage`)',
  'CI en verde',
  'Sin secretos',
  'Commits con Conventional Commits y referencia a issue',
];

function review({ result, unticked = 0, author = REVISOR }) {
  const items = CHECKLIST.map((item, i) => `- [${i < unticked ? ' ' : 'x'}] ${item}`).join('\n');
  return comment(author, `## Revisión de \`16-modelo-dataset-futbol\`\n\n${items}\n\n**Resultado:** ${result}\n\n**Comentarios:**\nRevisado.`);
}

const approved = (opts = {}) => review({ result: '✅ Aprobado', ...opts });
const changes = (opts = {}) => review({ result: '❌ Cambios solicitados', ...opts });
const applied = (sha = '7281754', author = RESPONSABLE) =>
  comment(author, `## Cambios aplicados\n\nCorregido en ${sha}:\n1. Bloqueante: el downgrade borra antes los registros.`);

const commitDates = async (sha) => COMMITS.get(sha) ?? null;
const check = (comments, theIssue = issue) => checkReview({ issue: theIssue, comments, commitDates });

test('una revisión aprobada del revisor permite cerrar', async () => {
  const res = await check([approved()]);
  assert.equal(res.ok, true);
  assert.equal(res.reason, 'approved');
});

test('sin revisión se reabre', async () => {
  const res = await check([comment(REVISOR, 'Todo bien')]);
  assert.deepEqual(res, { ok: false, problems: [MESSAGES.noReview] });
});

test('los comentarios de bots no cuentan como revisión', async () => {
  const res = await check([comment('github-actions', approved().body, 'Bot')]);
  assert.deepEqual(res.problems, [MESSAGES.noReview]);
});

test('el responsable no puede aprobarse a sí mismo', async () => {
  const res = await check([approved({ author: RESPONSABLE })]);
  assert.deepEqual(res.problems, [MESSAGES.invalidReview]);
});

test('una aprobación con un punto sin marcar no vale', async () => {
  const res = await check([approved({ unticked: 1 })]);
  assert.deepEqual(res.problems, [MESSAGES.invalidReview]);
});

test('«Aprobado» sin ✅ no vale', async () => {
  const res = await check([review({ result: 'Aprobado' })]);
  assert.deepEqual(res.problems, [MESSAGES.invalidReview]);
});

test('la plantilla sin editar (✅ y ❌ a la vez) no vale ni con cambios aplicados', async () => {
  const res = await check([review({ result: '✅ Aprobado / ❌ Cambios solicitados' }), applied()]);
  assert.deepEqual(res.problems, [MESSAGES.invalidReview]);
});

test('cambios solicitados sin respuesta del responsable se reabre', async () => {
  const res = await check([changes()]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('cambios solicitados seguidos de «Cambios aplicados» con el commit permite cerrar', async () => {
  const res = await check([changes(), applied()]);
  assert.equal(res.ok, true);
  assert.equal(res.reason, 'changes-applied');
  assert.equal(res.commit, '7281754');
});

test('la revisión que pide cambios puede dejar puntos sin marcar', async () => {
  const res = await check([changes({ unticked: 2 }), applied()]);
  assert.equal(res.ok, true);
});

test('vale el SHA completo del commit', async () => {
  const res = await check([changes(), applied('7281754abcdef0123456789abcdef0123456789')]);
  assert.equal(res.ok, true);
});

test('«Cambios aplicados» con un SHA que no existe no vale', async () => {
  const res = await check([changes(), applied('abc1234')]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('«Cambios aplicados» sin ningún SHA no vale', async () => {
  const res = await check([changes(), comment(RESPONSABLE, '## Cambios aplicados\n\nYa está corregido.')]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('un número que no es un commit (p. ej. el id de una ejecución) no vale', async () => {
  const res = await check([changes(), applied('45063906018')]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('«Cambios aplicados» de alguien que no es el responsable no vale', async () => {
  const res = await check([changes(), applied('7281754', 'madunguin')]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('una respuesta del responsable sin el encabezado fijo no vale', async () => {
  const res = await check([changes(), comment(RESPONSABLE, 'Corregido en 7281754, vuelve a mirarlo.')]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('«Cambios aplicados» anterior a la revisión no vale', async () => {
  const res = await check([applied(), changes()]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('citar un commit ya revisado (anterior a la revisión) no cierra la issue', async () => {
  const res = await check([changes(), applied('1111111')]);
  assert.equal(res.ok, false);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied, MESSAGES.staleCommit('1111111')]);
});

test('un commit anterior a la revisión, reescrito (rebase) después, no vale', async () => {
  const res = await check([changes(), applied('2222222')]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied, MESSAGES.staleCommit('2222222')]);
});

test('si se cita un commit anterior y otro posterior, vale el posterior', async () => {
  const res = await check([changes(), applied('1111111 7281754')]);
  assert.equal(res.ok, true);
  assert.equal(res.commit, '7281754');
});

test('una nueva petición de cambios exige otro «Cambios aplicados»', async () => {
  const res = await check([changes(), applied(), changes()]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('una petición de cambios posterior anula una aprobación anterior', async () => {
  const res = await check([approved(), changes()]);
  assert.deepEqual(res.problems, [MESSAGES.noChangesApplied]);
});

test('una aprobación posterior a los cambios aplicados también vale', async () => {
  const res = await check([changes(), applied(), approved()]);
  assert.equal(res.reason, 'approved');
});

test('sin tabla de Seguimiento, el responsable sale de los asignados', async () => {
  const sinTabla = { body: 'Sin tabla', assignees: [{ login: RESPONSABLE }] };
  assert.equal((await check([changes(), applied()], sinTabla)).ok, true);
  assert.deepEqual((await check([approved({ author: RESPONSABLE })], sinTabla)).problems, [MESSAGES.invalidReview]);
});

test('solo consulta un número acotado de SHA por comentario', async () => {
  const shas = Array.from({ length: 30 }, (_, i) => (0xabc0000 + i).toString(16));
  let lookups = 0;
  const counting = async () => {
    lookups += 1;
    return null;
  };
  await checkReview({ issue, comments: [changes(), applied(shas.join(' '))], commitDates: counting });
  assert.equal(lookups, 10);
});
