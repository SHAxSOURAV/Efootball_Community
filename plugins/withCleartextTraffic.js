const { withAndroidManifest, AndroidConfig } = require("expo/config-plugins");

/**
 * Enable android:usesCleartextTraffic="true" only when targeting an HTTP LAN/dev API URL.
 * Production builds using HTTPS leave cleartext traffic disabled.
 */
module.exports = function withCleartextTraffic(config) {
  const apiUrl = process.env.EXPO_PUBLIC_API_URL || "http://localhost:8001/api/v1";
  if (!apiUrl.startsWith("http://")) {
    return config;
  }

  return withAndroidManifest(config, (modConfig) => {
    const mainApplication =
      AndroidConfig.Manifest.getMainApplicationOrThrow(modConfig.modResults);
    mainApplication.$["android:usesCleartextTraffic"] = "true";
    return modConfig;
  });
};
