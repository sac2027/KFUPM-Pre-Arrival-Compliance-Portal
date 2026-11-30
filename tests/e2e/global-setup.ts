import { sql } from './db';

/** A fresh run starts with a clean throttle table: the suite deliberately fails sign-ins, and counters outlive runs. */
export default function globalSetup() {
  sql('DELETE FROM verify_attempts');
}
