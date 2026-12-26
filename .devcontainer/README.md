# Dev Container

Optional contributor environment for VS Code Dev Containers and GitHub Codespaces.

Python 3.12, Node 22.22.2+, backend extras `.[dev,raster]`, forwarded ports `8080` (API) and `5173` (Vite). Port `3000` is ignored because AeroBIM does not use Next.js. `AEROBIM_ENV` defaults to `development`; do not set `AEROBIM_SIGNOFF_PROFILE=customer_pilot` in this container.

After `post-create.sh` finishes, run the headless demo from `backend/`:

```bash
.venv/bin/python -m aerobim.tools.run_demo_ifc_acceptance_gate
```

For air-gapped deployment, use the Docker offline bundle rather than this dev container.
