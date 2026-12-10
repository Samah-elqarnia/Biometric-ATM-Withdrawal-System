// Genere les captures SYNTHETIQUES (deploy/make-demo-fixtures.py) dans un dossier temporaire jetable.
const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { REPO } = require('./support');

module.exports = async function globalSetup() {
  const venv = path.join(REPO, '.venv', 'bin', 'python');
  const python = process.env.E2E_PYTHON || (fs.existsSync(venv) ? venv : 'python3');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'atm-e2e-fixtures-'));
  execFileSync(python, [path.join(REPO, 'deploy', 'make-demo-fixtures.py'), dir], {
    cwd: REPO, stdio: 'pipe', env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
  });
  process.env.E2E_FIXTURES = dir;
  return async () => { fs.rmSync(dir, { recursive: true, force: true }); };
};
