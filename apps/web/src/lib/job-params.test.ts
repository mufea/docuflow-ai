import { describe, expect, it } from "vitest";
import { DEFAULT_JOB_FORM, buildJobParams, minimumFilesFor, parsePageList, parseRotations } from "./job-params";

describe("job params", () => {
  it("keeps page ranges as a string and lists as integers", () => {
    expect(parsePageList("2-5")).toBe("2-5");
    expect(parsePageList("1, 3, 4")).toEqual([1, 3, 4]);
  });

  it("parses rotate pairs", () => {
    expect(parseRotations("1:90,2:180")).toEqual({ 1: 90, 2: 180 });
  });

  it("builds merge params empty and split ranges", () => {
    expect(buildJobParams("merge", DEFAULT_JOB_FORM)).toEqual({});
    expect(buildJobParams("split", DEFAULT_JOB_FORM).ranges).toBe("1-2");
  });

  it("requires a password for unlock", () => {
    const params = buildJobParams("unlock", { ...DEFAULT_JOB_FORM, password: "secret-pass" });
    expect(params.password).toBe("secret-pass");
  });

  it("parses structured extraction schema", () => {
    const params = buildJobParams("extract_structured", DEFAULT_JOB_FORM);
    expect(params.schema).toMatchObject({ type: "object" });
  });

  it("requires two files for merge", () => {
    expect(minimumFilesFor("merge", "pdf+")).toBe(2);
    expect(minimumFilesFor("compress", "pdf")).toBe(1);
  });
});
