# Projet biométrique multimodal

Prototype académique de retrait d'espèces **simulé** par visage et
empreinte digitale. Trois livraisons cohabitent : `biometrics/` (étudiant 1),
`backend/` (étudiant 2) et `security/` (étudiant 3, confiance numérique).

Voir [backend/README.md](backend/README.md) pour installer le backend,
les migrations PostgreSQL et les tests. Contrat HTTP : [docs/api.md](docs/api.md).
Sécurité : [security/README.md](security/README.md) et
[docs/rapport/03_securite_conformite/README.md](docs/rapport/03_securite_conformite/README.md).

Depuis `v0.3-securite`, l'enrôlement et les retraits exigent une identité
authentifiée (JWT du personnel, DAB signé), les gabarits sont chiffrés en
AES-256-GCM et les retraits à risque demandent un TOTP. Sans clés configurées
dans l'environnement, les routes protégées **refusent** de fonctionner.

Ne jamais utiliser de données biométriques réelles : le détecteur et les
seuils restent des démonstrateurs, sans contrôle de vivacité.
