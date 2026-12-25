import list from "../../data/dashboards.json";

/**
 * The published dashboards. The list is empty until one is published; a dashboard has one view for each
 * tool it is published in.
 */
export type View = { tool: string; address: string; picture: string; width: number; height: number; alt: string };
export type Dashboard = { id: string; title: string; question: string; text: string; views: View[] };

export const DASHBOARDS = list.dashboards as Dashboard[];
