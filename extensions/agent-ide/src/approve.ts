import * as fs from "fs/promises";
import * as path from "path";
import * as vscode from "vscode";

export interface PendingChange {
  id: string;
  filePath: string;
  newContent: string;
  oldContent?: string;
  source: string;
  createdAt: number;
}

/**
 * Queues file writes until the user Approves. Never auto-applies.
 */
export class ApproveQueue {
  private items = new Map<string, PendingChange>();
  private readonly _onDidChange = new vscode.EventEmitter<void>();
  readonly onDidChange = this._onDidChange.event;

  list(): PendingChange[] {
    return [...this.items.values()].sort((a, b) => a.createdAt - b.createdAt);
  }

  enqueue(change: Omit<PendingChange, "id" | "createdAt"> & { id?: string }): PendingChange {
    const id = change.id || `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const item: PendingChange = {
      id,
      filePath: change.filePath,
      newContent: change.newContent,
      oldContent: change.oldContent,
      source: change.source,
      createdAt: Date.now(),
    };
    this.items.set(id, item);
    this._onDidChange.fire();
    return item;
  }

  async approve(id: string): Promise<void> {
    const item = this.items.get(id);
    if (!item) {
      throw new Error(`Unknown change ${id}`);
    }
    await fs.mkdir(path.dirname(item.filePath), { recursive: true });
    await fs.writeFile(item.filePath, item.newContent, "utf8");
    this.items.delete(id);
    this._onDidChange.fire();
  }

  reject(id: string): void {
    this.items.delete(id);
    this._onDidChange.fire();
  }

  async approveAll(): Promise<number> {
    const ids = [...this.items.keys()];
    for (const id of ids) {
      await this.approve(id);
    }
    return ids.length;
  }

  rejectAll(): number {
    const n = this.items.size;
    this.items.clear();
    this._onDidChange.fire();
    return n;
  }
}
