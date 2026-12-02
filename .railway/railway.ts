import { defineRailway, github, mongo, preserve, project, service, volume } from "railway/iac";

// Railway project for Running Pod (CTI-14). Pulled from Railway with `railway config pull`
// (MongoDB lines as Railway wrote them), then the API service added. Apply with
// `railway config plan` then `railway config apply`; Railway does not read this file on deploy.
// Variables are managed here: secret values are never written in this file. preserve() keeps
// whatever is set in the Railway dashboard (PHONE_KEYS, API_KEY, OPENROUTER_API_KEY).
export default defineRailway(() => {
  const MongoDB = mongo("MongoDB", { region: "iad" });
  // Volume 1 GB (Hobby, 27 Nov): MongoDB refuses index builds with under 500 MB free (its default
  // indexBuildMinAvailableDiskSpaceMB), and on Trial's 500 MB volume only about 223 MiB was free.
  MongoDB.deploy = { multiRegionConfig: { iad: { numReplicas: 1 } }, startCommand: "docker-entrypoint.sh mongod --ipv6 --bind_ip ::,0.0.0.0 --setParameter diagnosticDataCollectionEnabled=false" };
  MongoDB.networking = { privateNetworkEndpoint: "mongodb" };
  const mongodbVolume = volume("mongodb-volume", { alerts: { usage: { "100": {}, "80": {}, "95": {} } }, allowOnlineResize: true, region: "iad", sizeMB: 1024 });

  // Raw push batches and uploaded Sensor Logger exports (DATA_DIR=/data in server/Dockerfile).
  // 3 GB on Hobby (5 GB allowed): about 67 MB per streamed three-phone run, 45 to 150 MB of export
  // zips per run when uploaded as a fallback. Volumes can grow later but not shrink.
  const apiData = volume("api-data", {
    alerts: { usage: { "100": {}, "80": {}, "95": {} } },
    allowOnlineResize: true,
    region: "iad",
    sizeMB: 3072,
  });

  // FastAPI server plus the Pipeline. Built from server/Dockerfile with the repo root as the
  // build context, because the server imports the Pipeline from analysis/.
  const api = service("api", {
    source: github("imranrizkiputranto/running-pod", { branch: "main" }),
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "server/Dockerfile",
      watchPatterns: ["server/**", "analysis/runpod/**", "analysis/config/**", ".railway/**"],
    },
    deploy: {
      multiRegionConfig: { iad: { numReplicas: 1 } },
      healthcheckPath: "/",
      healthcheckTimeout: 120,
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 5,
    },
    env: {
      MONGO_URL: MongoDB.env.MONGO_URL,
      MONGO_DB: "runpod",
      PIPELINE_MODE: "runpod",
      PHONE_KEYS: preserve(),
      API_KEY: preserve(),
      OPENROUTER_API_KEY: preserve(),
      // Optional: the model the server asks (default openrouter/free in server/app/config.py). Set in the
      // Railway dashboard on 2 Dec; declared here so `railway config apply` keeps it.
      OPENROUTER_MODEL: preserve(),
      // The hosted dashboard's address (https://<dashboard domain>), so browsers may call the API
      // from it; set in the Railway dashboard once the dashboard's domain exists (comma-separated).
      CORS_ORIGINS: preserve(),
    },
    volumeMounts: { "/data": apiData },
  });

  // Hosted dashboard (decided 2 Dec): static React build served by Caddy, a separate service so a
  // dashboard change never restarts the API that receives the phones' data. Read-only for visitors
  // except follow-up questions (the API enforces it; VITE_READ_ONLY hides the controls). Railway
  // passes these variables to dashboard/Dockerfile as build arguments.
  const dashboard = service("dashboard", {
    source: github("imranrizkiputranto/running-pod", { branch: "main" }),
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "dashboard/Dockerfile",
      watchPatterns: ["dashboard/**"],
    },
    deploy: {
      multiRegionConfig: { iad: { numReplicas: 1 } },
      healthcheckPath: "/",
      healthcheckTimeout: 60,
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 5,
    },
    env: {
      VITE_API_BASE: "https://api-production-fedcae3e.up.railway.app",
      VITE_READ_ONLY: "true",
    },
  });

  return project("running-pod", {
    variables: { managed: true },
    resources: [MongoDB, mongodbVolume, api, apiData, dashboard],
  });
});
