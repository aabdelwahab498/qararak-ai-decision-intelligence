import { describe, expect, it } from "vitest";
import { adminCredentialsConfigured, identifierMatches } from "./admin-identifier";

describe("admin identifier matching", () => {
  it("accepts the configured username ignoring case and spaces", () => {
    expect(identifierMatches("  QARARAK ", "qararak", "samir@army.eg")).toBe(true);
  });

  it("accepts the configured email ignoring case and spaces", () => {
    expect(identifierMatches(" Samir@Army.EG ", "qararak", "samir@army.eg")).toBe(true);
  });

  it("rejects anything else, including an empty value", () => {
    expect(identifierMatches("admin", "qararak", "samir@army.eg")).toBe(false);
    expect(identifierMatches("qararak@army.eg", "qararak", "samir@army.eg")).toBe(false);
    expect(identifierMatches("   ", "qararak", "samir@army.eg")).toBe(false);
  });

  it("still works when no email is configured", () => {
    expect(identifierMatches("qararak", "qararak", "")).toBe(true);
    expect(identifierMatches("samir@army.eg", "qararak", "")).toBe(false);
  });

  it("requires a password and at least one identifier", () => {
    expect(adminCredentialsConfigured("qararak", "", "pw")).toBe(true);
    expect(adminCredentialsConfigured("", "samir@army.eg", "pw")).toBe(true);
    expect(adminCredentialsConfigured("", "", "pw")).toBe(false);
    expect(adminCredentialsConfigured("qararak", "", "")).toBe(false);
  });
});
