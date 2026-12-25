#!/usr/bin/env node
// EmailCheck MCP server launcher: spawns the zero-dependency Python
// stdio server (mcp_server.py) and pipes stdin/stdout through.
const { spawn } = require("child_process");
const path = require("path");

const server = path.join(__dirname, "..", "mcp_server.py");
const python = process.env.EMAILCHECK_PYTHON || "python3";
const child = spawn(python, [server], { stdio: "inherit" });

child.on("error", (err) => {
  console.error(
    "emailcheck-mcp: failed to start " + python + " (" + err.message + "). " +
    "Install Python 3.8+ or set EMAILCHECK_PYTHON to your interpreter."
  );
  process.exit(1);
});
child.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  else process.exit(code === null ? 1 : code);
});
