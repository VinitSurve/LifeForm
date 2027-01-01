import { describe, expect, it } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { App } from "../src/App";
import { createEncryptedBackupBundle } from "../src/lib/cryptoVault";

describe("LIFEFORM Web App navigation, simulator & backup crypto", () => {
  it("enters encrypted offline vault mode and runs What If? simulator", async () => {
    render(<App />);
    const offlineBtn = await screen.findByRole("button", { name: /Use Local Encrypted Vault/i });
    fireEvent.click(offlineBtn);
    expect(await screen.findByText(/Personal Health Overview/i)).toBeInTheDocument();

    const simLink = screen.getAllByRole("link", { name: /What If\? Lab/i })[0];
    fireEvent.click(simLink);
    expect(await screen.findByText(/What If\? Lifestyle Simulator/i)).toBeInTheDocument();

    const runBtn = screen.getByRole("button", { name: /Run Deterministic Simulation/i });
    fireEvent.click(runBtn);
    expect(await screen.findByText(/Explicit Assumptions & Limits/i)).toBeInTheDocument();
  });

  it("creates PBKDF2 + AES-GCM encrypted backup bundle", async () => {
    const json = await createEncryptedBackupBundle({ sample: "synthetic" }, "strong-pass-123");
    const parsed = JSON.parse(json);
    expect(parsed.format).toBe("LIFEFORM_ENCRYPTED_BACKUP_V1");
    expect(parsed.cipher).toBe("AES-256-GCM");
    expect(Array.isArray(parsed.ciphertext)).toBe(true);
  });
});
