import * as vscode from "vscode";
import { ApproveQueue, PendingChange } from "../approve";

export class ChangesTreeProvider implements vscode.TreeDataProvider<ChangeItem> {
  private readonly _onDidChangeTreeData = new vscode.EventEmitter<ChangeItem | undefined | null>();
  readonly onDidChangeTreeData = this._onDidChangeTreeData.event;

  constructor(private readonly queue: ApproveQueue) {
    queue.onDidChange(() => this._onDidChangeTreeData.fire(undefined));
  }

  refresh(): void {
    this._onDidChangeTreeData.fire(undefined);
  }

  getTreeItem(element: ChangeItem): vscode.TreeItem {
    return element;
  }

  getChildren(): Thenable<ChangeItem[]> {
    return Promise.resolve(this.queue.list().map((c) => new ChangeItem(c)));
  }
}

class ChangeItem extends vscode.TreeItem {
  constructor(public readonly change: PendingChange) {
    super(vscode.workspace.asRelativePath(change.filePath), vscode.TreeItemCollapsibleState.None);
    this.description = change.source;
    this.tooltip = change.filePath;
    this.contextValue = "agentIde.change";
    this.iconPath = new vscode.ThemeIcon("diff");
    this.command = {
      command: "vscode.open",
      title: "Open",
      arguments: [vscode.Uri.file(change.filePath)],
    };
  }
}

export function registerChangesCommands(
  context: vscode.ExtensionContext,
  queue: ApproveQueue,
  tree: ChangesTreeProvider
): void {
  context.subscriptions.push(
    vscode.commands.registerCommand("agentIde.approveAll", async () => {
      const n = await queue.approveAll();
      vscode.window.showInformationMessage(`Approved ${n} change(s)`);
      tree.refresh();
    }),
    vscode.commands.registerCommand("agentIde.rejectAll", () => {
      const n = queue.rejectAll();
      vscode.window.showInformationMessage(`Rejected ${n} change(s)`);
      tree.refresh();
    }),
    vscode.commands.registerCommand("agentIde.approveChange", async (item?: ChangeItem) => {
      if (!item) {
        return;
      }
      await queue.approve(item.change.id);
      tree.refresh();
    }),
    vscode.commands.registerCommand("agentIde.rejectChange", (item?: ChangeItem) => {
      if (!item) {
        return;
      }
      queue.reject(item.change.id);
      tree.refresh();
    })
  );
}
