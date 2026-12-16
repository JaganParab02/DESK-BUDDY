import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { writeFileSync } from "node:fs";
import openapiTS, { astToString } from "openapi-typescript";
const r = spawnSync(
  process.env.PYTHON || "python",
  ["-c", "import json; from main import app; print(json.dumps(app.openapi()))"],
  {
    cwd: new URL("../../backend/", import.meta.url),
    encoding: "utf8",
    env: {
      ...process.env,
      PYTHON_DOTENV_DISABLED: "1",
      DATABASE_URL: "sqlite://",
      JWT_SECRET_KEY: randomBytes(48).toString("hex"),
      DESKBUDDY_MODE: "development",
      DESKBUDDY_ROLE: "all",
    },
  },
);
if (r.status !== 0)
  throw Error(
    "OpenAPI export failed; select the backend Python interpreter with PYTHON.",
  );
writeFileSync(
  new URL("../src/api/schema.ts", import.meta.url),
  astToString(await openapiTS(JSON.parse(r.stdout))),
);
