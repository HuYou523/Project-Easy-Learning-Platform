import sys
sys.path.insert(0, r'g:\Ai_Project\projectStudyHelper\ai-engine')
from app.utils.file_scanner import scan_project
import os

src = r'G:\Ai_Project\projectStudyHelper\backend\easy_study_demo\storage\projects\19\source'
print(f'Path: {src}')
print(f'Exists: {os.path.exists(src)}')
print(f'Is dir: {os.path.isdir(src)}')

try:
    result = scan_project(src)
    tree = result.get('tree', 'NO TREE KEY')
    print(f'\nTree length: {len(tree)} chars')
    print(f'Tree preview (first 500 chars):\n{tree[:500]}')
except Exception as e:
    print(f'\nERROR: {e}')
    import traceback
    traceback.print_exc()
