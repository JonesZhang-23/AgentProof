// Run in contracts/ after npm ci. Emit the deployable artifact used by Web3.py.
const fs = require("node:fs");
const solc = require("solc");
const name = "src/AgentProofRegistry.sol";
const input = {
  language: "Solidity",
  sources: { [name]: { content: fs.readFileSync(name, "utf8") } },
  settings: {
    optimizer: { enabled: true, runs: 200 },
    evmVersion: "paris",
    outputSelection: { "*": { "*": ["abi", "evm.bytecode.object", "evm.deployedBytecode.object"] } }
  }
};
const output = JSON.parse(solc.compile(JSON.stringify(input), {
  import: path => ({ contents: fs.readFileSync("node_modules/" + path, "utf8") })
}));
for (const item of output.errors || []) console.error(item.formattedMessage);
const { abi, evm } = output.contracts[name].AgentProofRegistry;
fs.mkdirSync("../backend/app/blockchain", {recursive: true});
fs.writeFileSync("../backend/app/blockchain/registry.json", JSON.stringify({
  abi, bytecode: "0x" + evm.bytecode.object, runtime: "0x" + evm.deployedBytecode.object
}) + "\n");

