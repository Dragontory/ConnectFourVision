import type { Player } from "./types";

/** The API uses columns 0-6; people see columns 1-7. */
export const columnLabel = (column: number): number => column + 1;

export const playerName = (player: Player): string => (player === "red" ? "Red" : "Yellow");
