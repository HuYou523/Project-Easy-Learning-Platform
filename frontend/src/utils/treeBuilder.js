/**
 * buildFileTree — 将扁平文件列表转换为 el-tree 嵌套树形结构
 *
 * @param {Array<Object>} flatList - 后端返回的扁平文件数组
 *   每个元素格式:
 *   {
 *     fileId: 101,
 *     filePath: "src/main/java/com/example/Main.java",
 *     fileName: "Main.java",
 *     role: "启动入口",
 *     importanceLevel: "高"
 *   }
 *
 * @returns {Array<Object>} el-tree 所需的嵌套树形数组
 *   文件夹节点: { label, children }
 *   文件节点:   { label, isLeaf: true, ...原始字段 }
 *
 * 算法: 单次遍历 + Map 缓存目录路径 → 目录节点，O(N) 时间复杂度
 */
export function buildFileTree(flatList) {
  if (!flatList || !flatList.length) return []

  const pathMap = new Map()
  const roots = []

  const sorted = [...flatList].sort((a, b) =>
    a.filePath.localeCompare(b.filePath)
  )

  for (const file of sorted) {
    const segments = file.filePath.split('/')
    let parentChildren = roots

    for (let i = 0; i < segments.length - 1; i++) {
      const dirName = segments[i]
      const dirPath = segments.slice(0, i + 1).join("/")

      if (!pathMap.has(dirPath)) {
        const dirNode = {
          label: dirName,
          children: [],
        }
        pathMap.set(dirPath, dirNode)
        parentChildren.push(dirNode)
      }

      parentChildren = pathMap.get(dirPath).children
    }

    const fileName = file.fileName || segments[segments.length - 1]
    parentChildren.push({
      label: fileName,
      isLeaf: true,
      fileId: file.fileId || file.id,
      filePath: file.filePath,
      fileName: fileName,
      role: file.role,
      importanceLevel: file.importanceLevel,
    })
  }

  if (roots.length === 1 && !roots[0].isLeaf && roots[0].children) {
    return roots[0].children
  }

  return roots
}
