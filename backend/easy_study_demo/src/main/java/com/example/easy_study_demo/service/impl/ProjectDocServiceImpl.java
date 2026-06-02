package com.example.easy_study_demo.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.example.easy_study_demo.common.ResultCode;
import com.example.easy_study_demo.common.exception.BusinessException;
import com.example.easy_study_demo.config.ProjectStorageConfig;
import com.example.easy_study_demo.dto.response.ChunkResponse;
import com.example.easy_study_demo.dto.response.DocNode;
import com.example.easy_study_demo.dto.response.DualPaneData;
import com.example.easy_study_demo.entity.AiParseTask;
import com.example.easy_study_demo.entity.FileChunk;
import com.example.easy_study_demo.entity.ProjectFile;
import com.example.easy_study_demo.mapper.AiParseTaskMapper;
import com.example.easy_study_demo.mapper.FileChunkMapper;
import com.example.easy_study_demo.mapper.ProjectFileMapper;
import com.example.easy_study_demo.service.IProjectDocService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.stream.Collectors;
import java.util.stream.Stream;

@Slf4j
@Service
@RequiredArgsConstructor
public class ProjectDocServiceImpl implements IProjectDocService {

    private final AiParseTaskMapper aiParseTaskMapper;
    private final ProjectStorageConfig storageConfig;
    private final ProjectFileMapper projectFileMapper;
    private final FileChunkMapper fileChunkMapper;

    @Override
    public List<DocNode> getDocTree(Long projectId) {
        log.info("[DocService] 获取文档目录树, projectId={}", projectId);

        Path docPath = resolveDocPath(projectId);

        if (!Files.exists(docPath)) {
            log.warn("[DocService] 文档目录不存在: {}", docPath);
            throw new BusinessException(ResultCode.FILE_NOT_FOUND, "文档目录不存在");
        }

        List<DocNode> tree = new ArrayList<>();

        addFixedDocNodes(docPath, tree);
        addModuleNodes(docPath, tree);

        log.info("[DocService] 文档目录树构建完成, 共 {} 个顶层节点", tree.size());
        return tree;
    }

    @Override
    public String getDocContent(Long projectId, String relativePath) {
        log.info("[DocService] 读取文档内容, projectId={}, path={}", projectId, relativePath);

        Path docPath = resolveDocPath(projectId);
        Path fullPath = docPath.resolve(relativePath).normalize();

        validatePathSafety(docPath, fullPath);

        if (!Files.exists(fullPath)) {
            log.warn("[DocService] 文件不存在: {}", fullPath);
            throw new BusinessException(ResultCode.FILE_NOT_FOUND, "文件不存在: " + relativePath);
        }

        if (!Files.isRegularFile(fullPath)) {
            log.warn("[DocService] 路径不是文件: {}", fullPath);
            throw new BusinessException(ResultCode.FILE_PARSE_ERROR, "路径不是文件: " + relativePath);
        }

        try {
            String content = Files.readString(fullPath);
            log.info("[DocService] 文档读取成功, 大小: {} 字符", content.length());
            return content;
        } catch (IOException e) {
            log.error("[DocService] 读取文件失败: {}", fullPath, e);
            throw new BusinessException(ResultCode.FILE_PARSE_ERROR, "读取文件失败: " + relativePath);
        }
    }

    private Path resolveDocPath(Long projectId) {
        AiParseTask task = getLatestSuccessTask(projectId);

        if (!"SUCCESS".equals(task.getStatus())) {
            log.warn("[DocService] 文档尚未生成完成, projectId={}, status={}", projectId, task.getStatus());
            throw new BusinessException(ResultCode.PROJECT_PARSE_ERROR, "文档正在生成中，当前状态: " + task.getStatus());
        }

        String docResultPath = task.getDocResultPath();
        if (docResultPath == null || docResultPath.isBlank()) {
            Path fallbackPath = Paths.get(storageConfig.getParsedPath(projectId));
            if (Files.exists(fallbackPath)) {
                log.info("[DocService] doc_result_path为空，使用默认路径: {}", fallbackPath);
                return fallbackPath;
            }
            log.warn("[DocService] 未找到文档结果路径, projectId={}", projectId);
            throw new BusinessException(ResultCode.FILE_NOT_FOUND, "未找到文档结果路径");
        }

        Path resolvedPath = Paths.get(docResultPath);
        if (!Files.exists(resolvedPath)) {
            Path fallbackPath = Paths.get(storageConfig.getParsedPath(projectId));
            if (Files.exists(fallbackPath)) {
                log.info("[DocService] doc_result_path无效，使用默认路径: {}", fallbackPath);
                return fallbackPath;
            }
            log.warn("[DocService] 文档路径不存在: {}", resolvedPath);
            throw new BusinessException(ResultCode.FILE_NOT_FOUND, "文档路径不存在");
        }

        return resolvedPath;
    }

    private AiParseTask getLatestSuccessTask(Long projectId) {
        LambdaQueryWrapper<AiParseTask> wrapper = new LambdaQueryWrapper<AiParseTask>()
                .eq(AiParseTask::getProjectId, projectId)
                .orderByDesc(AiParseTask::getCreateTime)
                .last("LIMIT 1");

        AiParseTask task = aiParseTaskMapper.selectOne(wrapper);

        if (task == null) {
            task = new AiParseTask();
            task.setStatus("PENDING");
            task.setDocResultPath(storageConfig.getParsedPath(projectId));
            log.info("[DocService] 未找到ai_parse_task记录，使用默认路径, projectId={}", projectId);
        }

        return task;
    }

    private void validatePathSafety(Path basePath, Path fullPath) {
        if (!fullPath.startsWith(basePath.normalize())) {
            log.warn("[DocService] 路径安全校验失败，疑似目录穿越攻击: {}", fullPath);
            throw new BusinessException(ResultCode.PARAM_ERROR, "非法文件路径");
        }
    }

    private void addFixedDocNodes(Path docPath, List<DocNode> tree) {
        String[] fixedDocs = {
                "00_Project_Overview.md",
                "01_Core_Architecture.md",
                "03_Critical_Flows.md"
        };

        for (String docName : fixedDocs) {
            Path filePath = docPath.resolve(docName);
            if (Files.exists(filePath)) {
                DocNode node = DocNode.builder()
                        .label(formatLabel(docName))
                        .path(docName)
                        .isLeaf(true)
                        .children(null)
                        .build();
                tree.add(node);
            }
        }
    }

    private void addModuleNodes(Path docPath, List<DocNode> tree) {
        Path modulesDir = docPath.resolve("02_Modules");
        if (!Files.exists(modulesDir) || !Files.isDirectory(modulesDir)) {
            return;
        }

        List<DocNode> moduleChildren = new ArrayList<>();

        try (Stream<Path> walk = Files.list(modulesDir)) {
            walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".md"))
                    .sorted(Comparator.comparing(p -> p.getFileName().toString()))
                    .forEach(p -> {
                        String fileName = p.getFileName().toString();
                        DocNode child = DocNode.builder()
                                .label(formatLabel(fileName))
                                .path("02_Modules/" + fileName)
                                .isLeaf(true)
                                .children(null)
                                .build();
                        moduleChildren.add(child);
                    });
        } catch (IOException e) {
            log.error("[DocService] 读取模块目录失败: {}", modulesDir, e);
            return;
        }

        if (!moduleChildren.isEmpty()) {
            DocNode modulesNode = DocNode.builder()
                    .label("模块解析")
                    .path("02_Modules")
                    .isLeaf(false)
                    .children(moduleChildren)
                    .build();
            tree.add(modulesNode);
        }
    }

    private String formatLabel(String fileName) {
        if (fileName.endsWith(".md")) {
            fileName = fileName.substring(0, fileName.length() - 3);
        }
        return fileName.replace("_", " ");
    }

    @Override
    public DualPaneData getDualPaneData(Long projectId, Long fileId) {
        log.info("[DocService] 获取双屏联动数据, projectId={}, fileId={}", projectId, fileId);

        ProjectFile projectFile = projectFileMapper.selectById(fileId);
        if (projectFile == null || !projectFile.getProjectId().equals(projectId)) {
            throw new BusinessException(ResultCode.FILE_NOT_FOUND, "文件不存在或不属于该项目");
        }

        String sourceCode = getSourceCode(projectId, fileId);

        LambdaQueryWrapper<FileChunk> wrapper = new LambdaQueryWrapper<FileChunk>()
                .eq(FileChunk::getFileId, fileId)
                .orderByAsc(FileChunk::getStartLine);
        List<FileChunk> chunks = fileChunkMapper.selectList(wrapper);

        List<ChunkResponse> chunkResponses = chunks.stream()
                .map(chunk -> ChunkResponse.builder()
                        .id(chunk.getId())
                        .chunkTitle(chunk.getChunkTitle())
                        .explanation(chunk.getExplanation())
                        .startLine(chunk.getStartLine())
                        .endLine(chunk.getEndLine())
                        .isCoreLogic(chunk.getIsCoreLogic())
                        .build())
                .collect(Collectors.toList());

        log.info("[DocService] 双屏数据加载完成, chunks数量={}", chunkResponses.size());

        return DualPaneData.builder()
                .sourceCode(sourceCode)
                .filePath(projectFile.getFilePath())
                .chunks(chunkResponses)
                .build();
    }

    @Override
    public String getSourceCode(Long projectId, Long fileId) {
        log.info("[DocService] 读取源码文件, projectId={}, fileId={}", projectId, fileId);

        ProjectFile projectFile = projectFileMapper.selectById(fileId);
        if (projectFile == null || !projectFile.getProjectId().equals(projectId)) {
            throw new BusinessException(ResultCode.FILE_NOT_FOUND, "文件不存在或不属于该项目");
        }

        Path basePath = Paths.get(storageConfig.getSourcePath(projectId)).toAbsolutePath().normalize();
        Path sourcePath;

        String filePath = projectFile.getFilePath();
        Path filePathAsPath = Paths.get(filePath);
        if (filePathAsPath.isAbsolute()) {
            sourcePath = filePathAsPath.normalize();
        } else {
            sourcePath = basePath.resolve(filePath).normalize();
        }

        validatePathSafety(basePath, sourcePath);

        if (!Files.exists(sourcePath)) {
            log.warn("[DocService] 源码文件不存在: {}", sourcePath);
            throw new BusinessException(ResultCode.FILE_NOT_FOUND, "源码文件不存在: " + projectFile.getFilePath());
        }

        try {
            String content = Files.readString(sourcePath);
            log.info("[DocService] 源码读取成功, 大小: {} 字符", content.length());
            return content;
        } catch (IOException e) {
            log.error("[DocService] 读取源码失败: {}", sourcePath, e);
            throw new BusinessException(ResultCode.FILE_PARSE_ERROR, "读取源码失败");
        }
    }
}
