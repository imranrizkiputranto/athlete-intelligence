import { defineRailway, github, mongo, preserve, project, service, volume } from "railway/iac";

// Railway project for Running Pod (CTI-14). Pulled from Railway with `railway config pull`
// (MongoDB lines as Railway wrote them), then the API service added. Apply with
// `railway config plan` then `railway config apply`; Railway does not read this file on deploy.
// Variables are managed here: secret values are never written in this file. preserve() keeps
// whatever is set in the Railway dashboard (PHONE_KEYS, API_KEY, OPENROUTER_API_KEY).
export default defineRailway(() => {
  const MongoDB = mongo("MongoDB", { region: "iad" });
  MongoDB.deploy = { multiRegionConfig: { iad: { numReplicas: 1 } }, startCommand: "docker-entrypoint.sh mongod --ipv6 --bind_ip ::,0.0.0.0 --setParameter diagnosticDataCollectionEnabled=false" };
  MongoDB.networking = { privateNetworkEndpoint: "mongodb" };
  const mongodbVolume = volume("mongodb-volume", { alerts: { usage: { "100": {}, "80": {}, "95": {} } }, allowOnlineResize: true, region: "iad", sizeMB: 500 });

  // Raw push batches and uploaded Sensor Logger exports (DATA_DIR=/data in server/Dockerfile).
  // Trial allows 0.5 GB per volume; raise sizeMB after the upgrade to Hobby (5 GB).
  const apiData = volume("api-data", {
    alerts: { usage: { "100": {}, "80": {}, "95": {} } },
    allowOnlineResize: true,
    region: "iad",
    sizeMB: 500,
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
    },
    volumeMounts: { "/data": apiData },
  });

  return project("running-pod", {
    variables: { managed: true },
    resources: [MongoDB, mongodbVolume, api, apiData],
  });
});
