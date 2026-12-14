const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);

if (process.env.NODE_ENV === "production") {
  config.transformer.minifierPath = "metro-minify-terser";
  config.transformer.minifierConfig = {
    compress: {
      drop_console: true,
      drop_debugger: true,
    },
  };
}

module.exports = config;

