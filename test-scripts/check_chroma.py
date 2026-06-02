import chromadb
from collections import Counter

path = r'g:\Ai_Project\projectStudyHelper\storage\projects\chroma_db'
client = chromadb.PersistentClient(path=path)
coll = client.get_collection('project_codebase')

print(f'Total docs: {coll.count()}')

results = coll.get(where={'project_id': '19'}, include=['metadatas', 'documents'])
print(f'project_id=19 docs: {len(results["ids"])}')

if results['ids']:
    print('\n=== All entries ===')
    for i in range(len(results['ids'])):
        meta = results['metadatas'][i]
        doc_preview = results["documents"][i][:80] if results["documents"][i] else "(empty)"
        print(f'  [{i}] ID={results["ids"][i]} | class_name={meta.get("class_name","?")} | method={meta.get("method_name","?")} | chunk_type={meta.get("chunk_type","?")}')
        print(f'      doc: {doc_preview}...')

    class_names = [m.get('class_name', '?') for m in results['metadatas']]
    print(f'\nClass name distribution: {Counter(class_names)}')
