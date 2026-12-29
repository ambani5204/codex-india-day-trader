"""python run.py PATHS.json [stage ...]   stages: build evidence search controls select final shift economics report"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
if __name__ == '__main__':
    paths = json.load(open(sys.argv[1])); cfg = json.load(open(HERE + '/config.json')); st = sys.argv[2:] or ['build', 'evidence', 'search', 'controls', 'select', 'final', 'shift', 'economics', 'report']
    for s in st:
        m = __import__('nxr.' + s, fromlist=['main']); m.main(paths) if s == 'build' else m.main(cfg, paths)
