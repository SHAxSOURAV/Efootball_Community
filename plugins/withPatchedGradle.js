const { withDangerousMod } = require("expo/config-plugins");
const fs = require("fs/promises");
const path = require("path");

const PATCHED_GRADLE_URL =
  "https\\://services.gradle.org/distributions/gradle-9.9.4-bin.zip";

/**
 * Upgrade Android Gradle wrapper to 9.9.4 to remediate GHSA-586q-8676-p43g
 * while preserving full React Native / Expo SDK 58 AGP 9.x compatibility.
 */
module.exports = function withPatchedGradle(config) {
  return withDangerousMod(config, [
    "android",
    async (modConfig) => {
      if (modConfig.modRequest.introspect) {
        return modConfig;
      }
      const wrapperPath = path.join(
        modConfig.modRequest.platformProjectRoot,
        "gradle",
        "wrapper",
        "gradle-wrapper.properties"
      );
      const raw = await fs.readFile(wrapperPath, "utf8");
      const updated = raw.replace(
        /^distributionUrl=.*$/m,
        `distributionUrl=${PATCHED_GRADLE_URL}`
      );
      if (updated !== raw) {
        await fs.writeFile(wrapperPath, updated, "utf8");
      }
      return modConfig;
    },
  ]);
};
