# Projet biométrique multimodal

Prototype académique de retrait d'espèces **simulé** par visage et
empreinte digitale. Le package `biometrics/` et le backend `backend/`
sont présents ; les interfaces et la couche de sécurité ne le sont pas encore.

Voir [backend/README.md](backend/README.md) pour installer le backend,
les migrations PostgreSQL, les tests et les avertissements sur le mode
test-only. Contrat HTTP : [docs/api.md](docs/api.md).

Ne jamais utiliser de données biométriques réelles : à ce stade le backend
refuse toute authentification de production et le chiffrement AES-GCM
n'est pas intégré.
