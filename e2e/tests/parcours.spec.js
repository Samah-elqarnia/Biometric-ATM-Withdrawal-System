// Parcours de bout en bout (navigateur reel) sur la pile Compose : 6 scenarios documentes.
// Donnees client FICTIVES ; les images sont fournies explicitement par l'operateur.
// Les scenarios s'enchainent (mode serie) et partagent
// deux clients fictifs crees par le test lui-meme (CNIE uniques par execution).
const { test, expect } = require('@playwright/test');
const { sanitized, shot, biometricImage, uniqueCnie } = require('./support');

test.describe.configure({ mode: 'serial' });

const suffix = Math.random().toString(36).slice(2, 7).replace(/[^a-z]/g, 'x');
const clientA = { last: `Eessai${suffix}a`, first: 'Alice', cnie: uniqueCnie('A'), id: '' };
const clientB = { last: `Eessai${suffix}b`, first: 'Bruno', cnie: uniqueCnie('B'), id: '' };

// ---------- aides portail agence ----------
async function loginAgency(page, username) {
  await page.goto('/agency/login');
  await sanitized(async (secret) => {
    await page.getByLabel('Identifiant', { exact: true }).fill(username);
    await page.getByLabel('Mot de passe').fill(secret);
    await page.getByRole('button', { name: 'Se connecter' }).click();
    await expect(page.locator('.who')).toContainText(username);
  });
}

async function fillIdentity(page, client) {
  await page.locator('#f-last_name').fill(client.last);
  await page.locator('#f-first_name').fill(client.first);
  await page.locator('#f-cnie').fill(client.cnie);
  await page.locator('#f-phone').fill('0600000000');
  await page.locator('#f-email').fill('e2e@example.test');
}

async function consentAndVerify(page) {
  await page.getByLabel(/consent explicitement/).check();
  await page.getByLabel("J'ai vérifié la CNIE du client.").check();
}

// Enrolement complet par l'interface ; retourne l'identifiant du client.
async function enrollViaUi(page, client, imagePrefix) {
  await page.getByRole('link', { name: 'Enrôlement', exact: true }).click();
  await fillIdentity(page, client);
  await consentAndVerify(page);
  await page.getByRole('button', { name: 'Continuer vers la capture biométrique' }).click();
  await expect(page.getByRole('heading', { name: /étape 2 sur 2/ })).toBeVisible();
  await page.locator('#face-image').setInputFiles(biometricImage(`${imagePrefix}_FACE`));
  await page.locator('#fingerprint-image').setInputFiles(biometricImage(`${imagePrefix}_FINGERPRINT`));
  await page.getByRole('button', { name: 'Enrôler le client' }).click();
  const ok = page.getByText(/Client enrôlé avec succès/);
  await expect(ok).toBeVisible();
  const id = (await ok.textContent()).match(/identifiant : ([0-9a-f-]{36})/i)[1];
  await expect(page.getByRole('dialog', { name: 'Code TOTP du client' })).toBeVisible();
  return id;
}

async function closeTotp(page) {
  await page.getByRole('button', { name: /J'ai remis le code au client/ }).click();
  await expect(page.getByRole('dialog', { name: 'Code TOTP du client' })).toHaveCount(0);
}

// Ouvre la fiche d'un client depuis la liste (la session est en memoire : pas de rechargement).
async function openClientSheet(page, client) {
  await page.getByRole('link', { name: 'Clients', exact: true }).click();
  await page.getByLabel(/Filtrer par nom/).fill(client.last);
  const row = page.getByRole('row').filter({ hasText: client.last });
  for (let i = 0; i < 20 && (await row.count()) === 0; i += 1) {
    const next = page.getByRole('button', { name: 'Suivant' });
    if (await next.isDisabled()) break;
    await next.click();
  }
  await row.getByRole('link', { name: 'Fiche' }).click();
  await expect(page.getByRole('heading', { name: 'Fiche client' })).toBeVisible();
  await expect(page.locator('dl.details')).toBeVisible();
}

const field = (page, label) => page.locator('dt', { hasText: label }).locator('+ dd');

async function balance(page) {
  const text = await field(page, 'Solde fictif').textContent();
  return Number(text.replace(/[^0-9,]/g, '').replace(',', '.'));
}

// ---------- aides DAB ----------
async function atmStart(page, client, amountLabel) {
  await page.goto('/atm/');
  await page.getByRole('button', { name: 'Commencer' }).click();
  await page.locator('#identifier').fill(client.cnie);
  await page.getByRole('button', { name: 'Continuer' }).click();
  await page.getByRole('button', { name: "Retrait d'espèces" }).click();
  await page.getByRole('button', { name: amountLabel }).click();
  await page.getByRole('button', { name: 'Continuer' }).click();
}

async function atmBiometrics(page, imagePrefix) {
  await expect(page.getByRole('heading', { name: 'Vérification biométrique' })).toBeVisible();
  await page.getByLabel('Image du visage').setInputFiles(biometricImage(`${imagePrefix}_FACE`));
  await page.getByLabel("Image de l'empreinte").setInputFiles(biometricImage(`${imagePrefix}_FINGERPRINT`));
  await page.getByRole('button', { name: 'Vérifier' }).click();
}

// ---------- scenario 1 ----------
test('S1 connexion agent', async ({ page }) => {
  // Mauvais mot de passe : refus affiche, aucune session.
  await page.goto('/agency/login');
  await page.getByLabel('Identifiant', { exact: true }).fill('agent1');
  await page.getByLabel('Mot de passe').fill('mot-de-passe-incorrect-test');
  await page.getByRole('button', { name: 'Se connecter' }).click();
  await expect(page.locator('.notice-error, [role="alert"]').first()).toBeVisible();
  await expect(page.locator('.who')).toHaveCount(0);
  // Connexion valide : identite et role lus via /auth/me, menu de l'agent.
  await loginAgency(page, 'agent1');
  await expect(page.locator('.who')).toContainText('(Agent)');
  const menu = page.getByRole('navigation', { name: 'Navigation principale' });
  await expect(menu).toContainText('Enrôlement');
  await expect(menu).not.toContainText("Journal d'audit");
  // Aucun jeton ni secret en stockage navigateur.
  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }));
  expect(stored).not.toMatch(/eyJ|token|password/i);
  await shot(page, '01_connexion_agent');
  await page.getByRole('button', { name: 'Se déconnecter' }).click();
  await expect(page.getByRole('button', { name: 'Se connecter' })).toBeVisible();
});

// ---------- scenario 2 ----------
test('S2 creation client : le consentement est obligatoire', async ({ page }) => {
  await loginAgency(page, 'agent1');
  await page.getByRole('link', { name: 'Enrôlement', exact: true }).click();
  await fillIdentity(page, clientA);
  // Sans consentement ni verification de la CNIE : refus cote formulaire, rien n'avance.
  await page.getByRole('button', { name: 'Continuer vers la capture biométrique' }).click();
  await expect(page.getByText('Le consentement explicite du client est obligatoire.')).toBeVisible();
  await expect(page.getByText("L'agent doit confirmer avoir vérifié la CNIE.")).toBeVisible();
  await expect(page.getByRole('heading', { name: /étape 1 sur 2/ })).toBeVisible();
  await shot(page, '02a_consentement_requis');
  // Avec consentement explicite : passage a l'etape biometrique.
  await consentAndVerify(page);
  await page.getByRole('button', { name: 'Continuer vers la capture biométrique' }).click();
  await expect(page.getByRole('heading', { name: /étape 2 sur 2/ })).toBeVisible();
  await shot(page, '02b_consentement_accepte');
});

// ---------- scenario 3 ----------
test('S3 enrolement visage + empreinte', async ({ page }) => {
  await loginAgency(page, 'agent1');
  clientA.id = await enrollViaUi(page, clientA, 'A_ENROLL');
  await closeTotp(page);
  await shot(page, '03_enrolement_reussi');
  await page.getByRole('link', { name: 'Ouvrir la fiche client' }).click();
  await expect(field(page, 'Statut')).toHaveText('Actif');
  await expect(field(page, 'Références biométriques')).toHaveText('Actif');
  expect(await balance(page)).toBeGreaterThan(0);
  // Le QR TOTP n'est montre qu'une fois : absent de la fiche.
  await expect(page.getByAltText('QR code TOTP')).toHaveCount(0);
  // Un deuxieme client (utilise par les scenarios 5 et 6), enrole dans la meme session.
  clientB.id = await enrollViaUi(page, clientB, 'B_ENROLL');
  await closeTotp(page);
});

// ---------- scenario 4 ----------
test('S4 retrait DAB reussi', async ({ page, browser }) => {
  const agency = await (await browser.newContext({ ignoreHTTPSErrors: true })).newPage();
  await loginAgency(agency, 'agent1');
  await openClientSheet(agency, clientA);
  const before = await balance(agency);

  await atmStart(page, clientA, /500/);
  await shot(page, '04a_dab_biometrie');
  await atmBiometrics(page, 'A_VERIFY');
  await expect(page.getByRole('heading', { name: 'Confirmation' })).toBeVisible();
  await expect(page.locator('body')).not.toContainText(/score/i);
  await page.getByRole('button', { name: 'Confirmer le retrait' }).click();
  await expect(page.getByRole('heading', { name: 'Retrait accepté' })).toBeVisible();
  await shot(page, '04b_dab_retrait_accepte');

  // Cote agence : solde diminue de 500 et une operation acceptee apparait.
  await openClientSheet(agency, clientA);
  expect(await balance(agency)).toBe(before - 500);
  await expect(agency.getByRole('row').filter({ hasText: '500,00 DH' }).first()).toBeVisible();
  await shot(agency, '04c_agence_solde_apres_retrait');
  await agency.context().close();
});

// ---------- scenario 5 ----------
test("S5a biometrie refusee puis orientation vers l'agence", async ({ page }) => {
  for (let essai = 1; essai <= 3; essai += 1) {
    await atmStart(page, clientB, /200/);
    await atmBiometrics(page, 'OTHER');
    await expect(page.getByRole('heading', { name: 'Vérification refusée' })).toBeVisible();
    await expect(page.locator('body')).not.toContainText(/score/i);
    if (essai === 1) await shot(page, '05a_dab_verification_refusee');
    await page.getByRole('button', { name: "Retour à l'accueil" }).click();
  }
  // 4e demande : blocage, orientation vers l'agence, aucun retrait.
  await atmStart(page, clientB, /200/);
  await expect(page.getByRole('heading', { name: "Rendez-vous à l'agence" })).toBeVisible();
  await expect(page.locator('body')).toContainText("Aucun retrait n'a été effectué.");
  await shot(page, '05b_dab_rendez_vous_agence');
});

test("S5b secours a l'agence avec approbation du superviseur", async ({ page }) => {
  await loginAgency(page, 'agent1');
  await openClientSheet(page, clientB);
  const before = await balance(page);
  await page.getByRole('button', { name: 'Retrait de secours' }).click();
  await expect(page.getByRole('heading', { name: /Retrait de secours/ })).toBeVisible();
  await page.locator('#client-select').selectOption(clientB.id);
  await page.getByLabel("J'ai vérifié la CNIE du client.").check();
  await page.locator('#amount').fill('300');
  await page.locator('#motive').fill('Echec biometrique au DAB (test e2e)');
  await page.getByRole('button', { name: "Demander l'approbation du superviseur" }).click();
  await sanitized(async (secret) => {
    await page.locator('#sup-username').fill('supervisor1');
    await page.locator('#sup-password').fill(secret);
    await page.getByRole('button', { name: 'Approuver' }).click();
    await expect(page.getByText(/Approbation obtenue/)).toBeVisible();
  });
  await shot(page, '05c_secours_approbation_obtenue');
  await page.getByRole('button', { name: 'Exécuter le retrait' }).click();
  await expect(page.getByText(/Retrait de secours exécuté/)).toBeVisible();
  await shot(page, '05d_secours_execute');
  await openClientSheet(page, clientB);
  expect(await balance(page)).toBe(before - 300);
  await expect(page.getByRole('row').filter({ hasText: 'alternative' })).toHaveCount(1);
});

// ---------- scenario 6 ----------
test('S6 revocation et suppression par le superviseur', async ({ page, browser }) => {
  // Un agent ne dispose ni de la revocation ni de la suppression.
  const agent = await (await browser.newContext({ ignoreHTTPSErrors: true })).newPage();
  await loginAgency(agent, 'agent1');
  await openClientSheet(agent, clientA);
  await expect(agent.getByRole('button', { name: 'Supprimer le client' })).toHaveCount(0);
  await expect(agent.getByRole('button', { name: /Révoquer/ })).toHaveCount(0);
  await agent.context().close();

  await loginAgency(page, 'supervisor1');
  await expect(page.locator('.who')).toContainText('(Superviseur)');

  // Revocation des references biometriques du client A.
  await openClientSheet(page, clientA);
  await page.getByRole('button', { name: /Révoquer les références biométriques/ }).click();
  await shot(page, '06a_revocation_confirmation');
  await page.getByRole('dialog').getByRole('button', { name: 'Révoquer' }).click();
  await expect(page.getByText('Références biométriques révoquées.')).toBeVisible();
  await expect(field(page, 'Statut')).toHaveText('Révoqué');
  await shot(page, '06b_client_revoque');

  // Suppression (anonymisation) du client B.
  await openClientSheet(page, clientB);
  await page.getByRole('button', { name: 'Supprimer le client' }).click();
  await shot(page, '06c_suppression_confirmation');
  await page.getByRole('dialog').getByRole('button', { name: 'Supprimer' }).click();
  await expect(page.getByText('Client supprimé.')).toBeVisible();
  await expect(field(page, 'Statut')).toHaveText('Supprimé');
  await expect(page.locator('dl.details')).not.toContainText(clientB.last);
  await shot(page, '06d_client_supprime');
  await expect(page.getByRole('button', { name: 'Supprimer le client' })).toHaveCount(0);
});

test('S6b un client revoque ou supprime ne retire plus au DAB', async ({ page }) => {
  for (const [client, nom] of [[clientA, 'revoque'], [clientB, 'supprime']]) {
    await atmStart(page, client, /100/);
    // Refus a l'etape du defi : l'ecran de biometrie n'est jamais atteint, aucun retrait.
    await expect(page.getByText(/Identification impossible/)).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Vérification biométrique' })).toHaveCount(0);
    await expect(page.locator('body')).not.toContainText('Retrait accepté');
    await shot(page, `06e_dab_client_${nom}_refuse`);
  }
});
