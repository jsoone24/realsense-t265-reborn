"""Static consistency checks of the pinned RViz2/extra-msgs layer manifest (no network)."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RosVizLockTest(unittest.TestCase):
    def setUp(self):
        self.lock = json.loads((ROOT / 'dependencies-ros-viz.lock.json').read_text())
        self.base = json.loads((ROOT / 'dependencies-ros.lock.json').read_text())

    def test_entries_are_pinned_https_debs_inside_ros_viz(self):
        names = set()
        for item in self.lock['dependencies']:
            self.assertEqual(item['kind'], 'deb')
            self.assertTrue(item['url'].startswith(('https://repo.ros2.org/ubuntu/main/pool/',
                                                    'https://archive.ubuntu.com/ubuntu/pool/')), item['url'])
            self.assertTrue(item['path'].startswith('.deps/ros-viz/downloads/'))
            self.assertEqual(item['extract_to'], '.deps/ros-viz/prefix')
            self.assertRegex(item['sha256'], r'^[0-9a-f]{64}$')
            self.assertGreater(item['bytes'], 0)
            self.assertNotIn(item['name'], names)
            names.add(item['name'])

    def test_roots_present_budget_and_no_overlap_with_base_layer(self):
        names = {d['name'] for d in self.lock['dependencies']}
        for root in self.lock['roots']:
            self.assertIn(root, names)
        for required in ('ros-jazzy-tf2-msgs', 'ros-jazzy-nav-msgs', 'ros-jazzy-visualization-msgs',
                         'ros-jazzy-rviz2', 'ros-jazzy-rviz-default-plugins'):
            self.assertIn(required, names)
        self.assertFalse(names & {d['name'] for d in self.base['dependencies']})
        total = sum(d['bytes'] for d in self.lock['dependencies'])
        self.assertEqual(total, self.lock['total_bytes'])
        self.assertLessEqual(total, 600 * 1024 * 1024)
        self.assertEqual(self.lock['existing_layer_version_drift'], {})

    def test_repository_indices_were_signature_verified(self):
        labels = {r['label']: r for r in self.lock['repositories']}
        self.assertEqual(labels['ros']['signer'], 'C1CF6E31E6BADE8868B172B4F42ED6FBAB17C654')
        for repo in labels.values():
            self.assertRegex(repo['inrelease_sha256'], r'^[0-9a-f]{64}$')
            self.assertTrue(repo['indices'])

    def test_rviz_config_uses_documented_topics_and_map_frame(self):
        text = (ROOT / 'config/rviz/t265_live.rviz').read_text()
        self.assertIn('Fixed Frame: map', text)
        for topic in ('/t265/trajectory', '/t265/pose', '/t265/points', '/t265/map_cloud',
                      '/t265/depth/image_rect', '/t265/odom'):
            self.assertIn(f'Value: {topic}\n', text)
        for display in ('TF', 'Path', 'Pose', 'Odometry', 'PointCloud2', 'Image'):
            self.assertIn(f'Class: rviz_default_plugins/{display}\n', text)


if __name__ == '__main__':
    unittest.main()
