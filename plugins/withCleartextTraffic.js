const { withAndroidManifest, AndroidConfig } = require("expo/config-plugins");

/**
 * Android manifest hardening:
 * - Disables android:allowBackup to prevent adb backup extraction of app storage.
 * - Enables android:usesCleartextTraffic="true" ONLY when targeting an HTTP LAN/dev API URL;
 *   HTTPS production builds explicitly set android:usesCleartextTraffic="false".
 */
module.exports = function withCleartextTraffic(config) {
  const apiUrl = process.env.EXPO_PUBLIC_API_URL || "http://localhost:8001/api/v1";
  const allowCleartext = apiUrl.startsWith("http://");

  return withAndroidManifest(config, (modConfig) => {
    const mainApplication =
      AndroidConfig.Manifest.getMainApplicationOrThrow(modConfig.modResults);
    mainApplication.$["android:allowBackup"] = "false";
    mainApplication.$["android:usesCleartextTraffic"] = allowCleartext
      ? "true"
      : "false";
    return modConfig;
  });
};
