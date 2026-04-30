import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 50 },  // Ramp up to 50 users
    { duration: '1m', target: 50 },   // Stay at 50 users
    { duration: '30s', target: 0 },   // Ramp down
  ],
};

export default function () {
  // Test public endpoint
  const res1 = http.get('http://localhost:8000/public');
  
  // Only expect 200 or 429 (Too Many Requests)
  check(res1, {
    'public status is 200 or 429': (r) => r.status === 200 || r.status === 429,
  });

  // Small sleep to simulate realistic user pacing
  sleep(0.1);
}
