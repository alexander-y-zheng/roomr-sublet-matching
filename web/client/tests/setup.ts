import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { MotionGlobalConfig } from "framer-motion";
import { afterEach } from "vitest";

// jsdom never finishes framer-motion's animations, so an exiting toast would stay mounted; tests
// skip them (the light-up test turns them back on).
MotionGlobalConfig.skipAnimations = true;

afterEach(() => cleanup());
