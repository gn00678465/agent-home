const { Plugin } = require("obsidian");

// Obsidian writes `canvas.data` to disk. After a style change, Advanced Canvas 7.1.4 requests a
// save without refreshing `canvas.data`, so the mark stays on screen but never reaches the file.
// Remove this plugin once this is fixed:
// https://github.com/Developer-Mike/obsidian-advanced-canvas/issues/449
module.exports = class extends Plugin {
  onload() {
    this.registerEvent(
      this.app.workspace.on("advanced-canvas:node-changed", (canvas, node) => {
        const saved = canvas.data?.nodes?.find((n) => n.id === node.id);
        const styles = (n) => JSON.stringify(n.styleAttributes ?? {});
        if (saved && styles(saved) !== styles(node.getData())) canvas.data = canvas.getData();
      }),
    );
  }
};
