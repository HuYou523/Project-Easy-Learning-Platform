package com.example.easy_study_demo.service.impl;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Lazy;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.scheduling.annotation.Async;
import org.springframework.web.multipart.MultipartFile;
import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.example.easy_study_demo.client.AiEngineClient;
import com.example.easy_study_demo.config.ProjectStorageConfig;
import com.example.easy_study_demo.dto.request.CompleteRequestDTO;
import com.example.easy_study_demo.dto.request.ProjectSubmitDTO;
import com.example.easy_study_demo.dto.response.ProjectImportResponse;
import com.example.easy_study_demo.dto.response.ProjectListItem;
import com.example.easy_study_demo.dto.response.TaskProgressResponse;
import com.example.easy_study_demo.dto.response.TokenResponse;
import com.example.easy_study_demo.entity.AiParseTask;
import com.example.easy_study_demo.entity.FileChunk;
import com.example.easy_study_demo.entity.FileFaq;
import com.example.easy_study_demo.entity.FileSummary;
import com.example.easy_study_demo.entity.Project;
import com.example.easy_study_demo.entity.ProjectFile;
import com.example.easy_study_demo.entity.TermDictionary;
import com.example.easy_study_demo.common.exception.BusinessException;
import com.example.easy_study_demo.mapper.AiParseTaskMapper;
import com.example.easy_study_demo.mapper.FileChunkMapper;
import com.example.easy_study_demo.mapper.FileFaqMapper;
import com.example.easy_study_demo.mapper.FileSummaryMapper;
import com.example.easy_study_demo.mapper.ProjectFileMapper;
import com.example.easy_study_demo.mapper.ProjectMapper;
import com.example.easy_study_demo.mapper.TermDictionaryMapper;
import com.example.easy_study_demo.service.IProjectService;
import com.example.easy_study_demo.service.IFileChunkService;
import com.example.easy_study_demo.service.IFileSummaryService;
import com.example.easy_study_demo.service.IFileFaqService;
import com.example.easy_study_demo.service.ITermDictionaryService;
import com.example.easy_study_demo.service.IProjectFileService;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.example.easy_study_demo.utils.GitUtils;
import com.example.easy_study_demo.utils.ZipUtils;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

@SuppressWarnings("unchecked")
@Slf4j
@Service
@RequiredArgsConstructor
public class ProjectServiceImpl extends ServiceImpl<ProjectMapper, Project> implements IProjectService {

    @Autowired
    @Lazy
    private IProjectService self;

    private final GitUtils gitUtils;
    private final ZipUtils zipUtils;
    private final ProjectStorageConfig storageConfig;
    private final AiEngineClient aiEngineClient;
    private final RedisTemplate<String, String> redisTemplate;
    private final AiParseTaskMapper aiParseTaskMapper;
    private final ProjectFileMapper projectFileMapper;
    private final FileChunkMapper fileChunkMapper;
    private final FileSummaryMapper fileSummaryMapper;
    private final FileFaqMapper fileFaqMapper;
    private final TermDictionaryMapper termDictionaryMapper;
    private final IProjectFileService projectFileService;
    private final IFileChunkService fileChunkService;
    private final IFileSummaryService fileSummaryService;
    private final IFileFaqService fileFaqService;
    private final ITermDictionaryService termDictionaryService;

    private static final String TOKEN_PREFIX = "sse:token:";
    private static final long TOKEN_EXPIRE_SECONDS = 300;

    @Override
    public ProjectImportResponse importFromGitHub(ProjectSubmitDTO dto, Boolean force, String action) {
        boolean forceFlag = force != null && force;
        log.info("开始从 GitHub 导入项目：{}, force={}, action={}", dto.getGithubUrl(), forceFlag, action);

        String projectName = gitUtils.extractProjectName(dto.getGithubUrl());
        String fileHash = gitUtils.getLatestCommitSha(dto.getGithubUrl(), dto.getBranch());
        log.info("GitHub 项目 Commit SHA: {}", fileHash);

        Project existingProject = findProjectByHash(fileHash);
        if (existingProject != null && !forceFlag && !"force".equals(action) && !"resume".equals(action)) {
            log.info("发现重复项目，fileHash={}, projectId={}", fileHash, existingProject.getId());
            String historyStatus = resolveHistoryStatus(existingProject);
            return ProjectImportResponse.builder()
                    .projectId(existingProject.getId())
                    .projectName(existingProject.getProjectName())
                    .localPath(existingProject.getSourcePath())
                    .status(existingProject.getStatus().intValue())
                    .message("发现已存在的项目版本")
                    .isDuplicate(true)
                    .historyStatus(historyStatus)
                    .build();
        }

        if (existingProject != null && ("force".equals(action) || forceFlag)) {
            log.info("强制重新解析，重置项目状态, projectId={}", existingProject.getId());
            resetProjectForReparse(existingProject);
            self.triggerAiAnalysis(existingProject.getId(), existingProject.getSourcePath(), "force");
            return ProjectImportResponse.builder()
                    .projectId(existingProject.getId())
                    .projectName(existingProject.getProjectName())
                    .localPath(existingProject.getSourcePath())
                    .status(1)
                    .message("已强制重新提交解析任务")
                    .isDuplicate(false)
                    .taskId(existingProject.getId().toString())
                    .build();
        }

        if (existingProject != null && "resume".equals(action)) {
            log.info("断点续传，projectId={}", existingProject.getId());
            resetProjectForReparse(existingProject);
            self.triggerAiAnalysis(existingProject.getId(), existingProject.getSourcePath(), "resume");
            return ProjectImportResponse.builder()
                    .projectId(existingProject.getId())
                    .projectName(existingProject.getProjectName())
                    .localPath(existingProject.getSourcePath())
                    .status(1)
                    .message("已从中断处继续解析")
                    .isDuplicate(false)
                    .taskId(existingProject.getId().toString())
                    .build();
        }

        Project project = createProjectRecord("github", dto.getGithubUrl(), projectName, fileHash);
        String sourcePath = storageConfig.getSourcePath(project.getId());
        try {
            gitUtils.cloneRepository(dto.getGithubUrl(), sourcePath, dto.getBranch());
            normalizeProject(sourcePath, project.getId());
            updateProjectStatus(project.getId(), (byte) 2, "导入成功");

            self.triggerAiAnalysis(project.getId(), sourcePath, "new");

            return ProjectImportResponse.builder()
                    .projectId(project.getId())
                    .projectName(projectName)
                    .localPath(sourcePath)
                    .status(2)
                    .message("项目导入成功")
                    .isDuplicate(false)
                    .taskId(project.getId().toString())
                    .build();
        } catch (Exception e) {
            log.error("GitHub项目导入失败", e);
            updateProjectStatus(project.getId(), (byte) 3, "导入失败: " + e.getMessage());
            deleteDirectory(Paths.get(sourcePath).toFile());
            throw new BusinessException("项目导入失败: " + e.getMessage());
        }
    }

    @Override
    public ProjectImportResponse importFromZip(MultipartFile zipFile, Boolean force, String action) {
        boolean forceFlag = force != null && force;
        log.info("开始从 ZIP 文件导入项目：{}, force={}, action={}", zipFile.getOriginalFilename(), forceFlag, action);
        log.info("当前工作目录：{}", System.getProperty("user.dir"));

        if (zipFile.getSize() > storageConfig.getMaxSizeBytes()) {
            throw new BusinessException("文件大小超过限制：" + storageConfig.getMaxSizeMb() + "MB");
        }

        String fileHash = zipUtils.calculateMd5(zipFile);
        log.info("ZIP 文件 MD5: {}", fileHash);

        if (fileHash != null) {
            Project existingProject = findProjectByHash(fileHash);
            if (existingProject != null && !forceFlag && !"force".equals(action) && !"resume".equals(action)) {
                log.info("发现重复项目，fileHash={}, projectId={}", fileHash, existingProject.getId());
                String historyStatus = resolveHistoryStatus(existingProject);
                return ProjectImportResponse.builder()
                        .projectId(existingProject.getId())
                        .projectName(existingProject.getProjectName())
                        .localPath(existingProject.getSourcePath())
                        .status(existingProject.getStatus().intValue())
                        .message("发现已存在的项目版本")
                        .isDuplicate(true)
                        .historyStatus(historyStatus)
                        .build();
            }

            if (existingProject != null && ("force".equals(action) || forceFlag)) {
                log.info("强制重新解析，重置项目状态, projectId={}", existingProject.getId());
                resetProjectForReparse(existingProject);
                self.triggerAiAnalysis(existingProject.getId(), existingProject.getSourcePath(), "force");
                return ProjectImportResponse.builder()
                        .projectId(existingProject.getId())
                        .projectName(existingProject.getProjectName())
                        .localPath(existingProject.getSourcePath())
                        .status(1)
                        .message("已强制重新提交解析任务")
                        .isDuplicate(false)
                        .taskId(existingProject.getId().toString())
                        .build();
            }

            if (existingProject != null && "resume".equals(action)) {
                log.info("断点续传，projectId={}", existingProject.getId());
                resetProjectForReparse(existingProject);
                self.triggerAiAnalysis(existingProject.getId(), existingProject.getSourcePath(), "resume");
                return ProjectImportResponse.builder()
                        .projectId(existingProject.getId())
                        .projectName(existingProject.getProjectName())
                        .localPath(existingProject.getSourcePath())
                        .status(1)
                        .message("已从中断处继续解析")
                        .isDuplicate(false)
                        .taskId(existingProject.getId().toString())
                        .build();
            }
        }

        String projectName = zipUtils.extractProjectName(zipFile);
        Project project = createProjectRecord("local", "local:" + zipFile.getOriginalFilename(), projectName, fileHash);

        String sourcePath = storageConfig.getSourcePath(project.getId());

        File zipTempFile = null;
        try {
            zipTempFile = File.createTempFile("upload_", "_" + zipFile.getOriginalFilename());
            zipFile.transferTo(zipTempFile);
            log.info("[ZIP清理] 临时压缩包已转存: {} ({} bytes)", zipTempFile.getAbsolutePath(), zipTempFile.length());

            zipUtils.extractZipWithRootCheck(zipTempFile, sourcePath);
            normalizeProject(sourcePath, project.getId());
            updateProjectStatus(project.getId(), (byte) 2, "导入成功");

            self.triggerAiAnalysis(project.getId(), sourcePath, "new");

            return ProjectImportResponse.builder()
                    .projectId(project.getId())
                    .projectName(projectName)
                    .localPath(sourcePath)
                    .status(2)
                    .message("项目导入成功")
                    .isDuplicate(false)
                    .taskId(project.getId().toString())
                    .build();
        } catch (Exception e) {
            log.error("ZIP项目导入失败", e);
            updateProjectStatus(project.getId(), (byte) 3, "导入失败: " + e.getMessage());
            deleteDirectory(Paths.get(sourcePath).toFile());
            throw new BusinessException("项目导入失败: " + e.getMessage());
        } finally {
            if (zipTempFile != null && zipTempFile.exists()) {
                boolean deleted = zipTempFile.delete();
                if (deleted) {
                    log.info("[ZIP清理] 临时压缩包已删除: {}", zipTempFile.getAbsolutePath());
                } else {
                    log.warn("[ZIP清理] 临时压缩包删除失败，请手动清理: {}", zipTempFile.getAbsolutePath());
                }
            }
        }
    }

    @Override
    public String normalizeProject(String localPath, Long projectId) {
        log.info("标准化项目目录: {}", localPath);

        Path sourcePath = Paths.get(localPath);
        if (!Files.exists(sourcePath)) {
            throw new BusinessException("项目目录不存在: " + localPath);
        }

        Path parsedPath = Paths.get(storageConfig.getParsedPath(projectId));
        try {
            Files.createDirectories(parsedPath);
            Path metadataPath = parsedPath.resolve("metadata.json");
            String metadata = String.format("{\"projectId\": %d, \"sourcePath\": \"%s\"}", projectId, localPath);
            Files.writeString(metadataPath, metadata);

            log.info("项目标准化完成: {}", parsedPath);
            return parsedPath.toString();
        } catch (Exception e) {
            log.error("项目标准化失败", e);
            throw new BusinessException("项目标准化失败: " + e.getMessage());
        }
    }

    @Async("asyncTaskExecutor")
    @Override
    public void triggerAiAnalysis(Long projectId, String sourcePath, String action) {
        String absoluteSourcePath = Paths.get(sourcePath).toAbsolutePath().normalize().toString();
        String effectiveAction = (action != null) ? action : "new";
        log.info("【异步任务】开始调用 Python AI 引擎解析项目，projectId: {}, sourcePath: {}, action: {}", projectId, absoluteSourcePath,
                effectiveAction);

        AiParseTask task = new AiParseTask();
        task.setProjectId(projectId);
        task.setUserId(null);
        task.setRepoUrl(absoluteSourcePath);
        task.setStatus("PENDING");
        task.setProgress(0);
        task.setCreateTime(LocalDateTime.now());
        task.setUpdateTime(LocalDateTime.now());
        aiParseTaskMapper.insert(task);
        log.info("【异步任务】AI 解析任务已入库, taskId={}, status=PENDING", task.getId());

        try {
            String pythonTaskId = aiEngineClient.submitAnalyzeTask(absoluteSourcePath, String.valueOf(projectId),
                    effectiveAction);
            log.info("【异步任务】AI 引擎已接受任务，projectId: {}, pythonTaskId: {}, action: {}", projectId, pythonTaskId,
                    effectiveAction);

            task.setPythonTaskId(pythonTaskId);
            task.setStatus("RUNNING");
            task.setUpdateTime(LocalDateTime.now());
            aiParseTaskMapper.updateById(task);

            updateProjectStatus(projectId, (byte) 2, "AI 解析中");
        } catch (Exception e) {
            log.error("【异步任务】AI 引擎解析失败，projectId: {}", projectId, e);

            task.setStatus("FAILED");
            task.setErrorMessage("AI 引擎调用失败: " + e.getMessage());
            task.setUpdateTime(LocalDateTime.now());
            aiParseTaskMapper.updateById(task);

            updateProjectStatus(projectId, (byte) 4, "AI 解析失败: " + e.getMessage());
        }
    }

    @Override
    public TaskProgressResponse queryProgress(Long projectId) {
        log.debug("查询项目进度, projectId={}", projectId);

        AiParseTask latestTask = aiParseTaskMapper.selectOne(
                new LambdaQueryWrapper<AiParseTask>()
                        .eq(AiParseTask::getProjectId, projectId)
                        .orderByDesc(AiParseTask::getCreateTime)
                        .last("LIMIT 1"));

        if (latestTask == null) {
            log.warn("未找到项目的解析任务, projectId={}", projectId);
            return TaskProgressResponse.builder()
                    .projectId(projectId)
                    .pythonTaskId(null)
                    .status("PENDING")
                    .progress(0)
                    .message("暂无解析任务")
                    .build();
        }

        if (latestTask.getPythonTaskId() != null && !latestTask.getPythonTaskId().isEmpty()) {
            try {
                Map<String, Object> pythonProgress = aiEngineClient.queryTaskProgress(latestTask.getPythonTaskId());
                String pyStatus = (String) pythonProgress.get("status");
                int pyProgress = (int) pythonProgress.get("progress");
                String pyMessage = (String) pythonProgress.get("message");
                String pyError = (String) pythonProgress.get("error");
                String pyOutputDir = (String) pythonProgress.get("output_dir");
                double pyElapsed = (double) pythonProgress.get("elapsed_seconds");

                if (!"UNKNOWN".equals(pyStatus)) {
                    latestTask.setStatus(pyStatus);
                    latestTask.setProgress(pyProgress);
                    if (pyError != null && !pyError.isEmpty()) {
                        latestTask.setErrorMessage(pyError);
                    }
                    if (pyOutputDir != null && !pyOutputDir.isEmpty()) {
                        latestTask.setDocResultPath(pyOutputDir);
                    }
                    latestTask.setUpdateTime(LocalDateTime.now());
                    aiParseTaskMapper.updateById(latestTask);

                    return TaskProgressResponse.builder()
                            .projectId(projectId)
                            .pythonTaskId(latestTask.getPythonTaskId())
                            .status(pyStatus)
                            .progress(pyProgress)
                            .message(pyMessage)
                            .error(pyError != null && !pyError.isEmpty() ? pyError : null)
                            .outputDir(pyOutputDir != null && !pyOutputDir.isEmpty() ? pyOutputDir : null)
                            .elapsedSeconds(pyElapsed)
                            .build();
                } else {
                    log.debug("Python 引擎返回 UNKNOWN，回退到数据库状态: dbStatus={}", latestTask.getStatus());
                }
            } catch (Exception e) {
                log.warn("查询 Python 引擎进度异常, projectId={}, error={}，回退到数据库状态", projectId, e.getMessage());
            }
        }

        if ("SUCCESS".equals(latestTask.getStatus()) || "FAILED".equals(latestTask.getStatus())) {
            return TaskProgressResponse.builder()
                    .projectId(projectId)
                    .pythonTaskId(latestTask.getPythonTaskId())
                    .status(latestTask.getStatus())
                    .progress(latestTask.getProgress() != null ? latestTask.getProgress() : 0)
                    .message(mapStatusToMessage(latestTask.getStatus()))
                    .error(latestTask.getErrorMessage())
                    .docResultPath(latestTask.getDocResultPath())
                    .outputDir(latestTask.getDocResultPath())
                    .elapsedSeconds(0.0)
                    .build();
        }

        Project project = getById(projectId);
        if (project != null && project.getStatus() != null) {
            if (project.getStatus() == 3) {
                return TaskProgressResponse.builder()
                        .projectId(projectId)
                        .pythonTaskId(latestTask.getPythonTaskId())
                        .status("SUCCESS")
                        .progress(100)
                        .message("解析完成")
                        .docResultPath(latestTask.getDocResultPath())
                        .outputDir(latestTask.getDocResultPath())
                        .elapsedSeconds(0.0)
                        .build();
            } else if (project.getStatus() == 4) {
                return TaskProgressResponse.builder()
                        .projectId(projectId)
                        .pythonTaskId(latestTask.getPythonTaskId())
                        .status("FAILED")
                        .progress(latestTask.getProgress() != null ? latestTask.getProgress() : 0)
                        .message("解析失败")
                        .error(latestTask.getErrorMessage())
                        .elapsedSeconds(0.0)
                        .build();
            }
        }

        return TaskProgressResponse.builder()
                .projectId(projectId)
                .pythonTaskId(latestTask.getPythonTaskId())
                .status(latestTask.getStatus())
                .progress(latestTask.getProgress() != null ? latestTask.getProgress() : 0)
                .message(mapStatusToMessage(latestTask.getStatus()))
                .error(latestTask.getErrorMessage())
                .docResultPath(latestTask.getDocResultPath())
                .build();
    }

    private String resolveHistoryStatus(Project project) {
        if (project.getStatus() == 3) {
            return "SUCCESS";
        } else if (project.getStatus() == 4) {
            return "FAILED";
        }
        AiParseTask latestTask = aiParseTaskMapper.selectOne(
                new LambdaQueryWrapper<AiParseTask>()
                        .eq(AiParseTask::getProjectId, project.getId())
                        .orderByDesc(AiParseTask::getCreateTime)
                        .last("LIMIT 1"));
        if (latestTask != null) {
            return latestTask.getStatus();
        }
        return "UNKNOWN";
    }

    private String mapStatusToMessage(String status) {
        if (status == null)
            return "未知状态";
        return switch (status) {
            case "PENDING" -> "任务排队中...";
            case "RUNNING" -> "正在解析中...";
            case "SUCCESS" -> "解析完成";
            case "FAILED" -> "解析失败";
            default -> "未知状态: " + status;
        };
    }

    private Project createProjectRecord(String sourceType, String sourcePath, String projectName, String fileHash) {
        Project project = new Project();
        project.setSourceType(sourceType);
        project.setSourcePath(sourcePath);
        project.setFileHash(fileHash);
        if ("github".equals(sourceType)) {
            project.setGithubUrl(sourcePath);
        }
        project.setProjectName(projectName);
        project.setStatus((byte) 1);
        project.setIsStandard(false);
        save(project);
        return project;
    }

    private Project findProjectByHash(String fileHash) {
        if (fileHash == null || fileHash.isBlank()) {
            return null;
        }
        LambdaQueryWrapper<Project> wrapper = new LambdaQueryWrapper<Project>()
                .eq(Project::getFileHash, fileHash)
                .orderByDesc(Project::getCreatedAt)
                .last("LIMIT 1");
        return getOne(wrapper);
    }

    private void resetProjectForReparse(Project project) {
        log.info("重置项目状态, projectId={}, 原状态={}", project.getId(), project.getStatus());
        project.setStatus((byte) 1);
        project.setDocumentPath(null);
        updateById(project);
        log.info("项目状态已重置为 PENDING, projectId={}", project.getId());
    }

    private void updateProjectStatus(Long projectId, Byte status, String message) {
        Project project = getById(projectId);
        if (project != null) {
            project.setStatus(status);
            updateById(project);
        }
    }

    private void deleteDirectory(File directory) {
        if (directory == null || !directory.exists()) {
            return;
        }
        File[] files = directory.listFiles();
        if (files != null) {
            for (File file : files) {
                if (file.isDirectory()) {
                    deleteDirectory(file);
                } else {
                    file.delete();
                }
            }
        }
        directory.delete();
    }

    @Override
    public TokenResponse generateSseToken(Long projectId) {
        log.info("【SSE Token】开始生成直连 Token，projectId: {}", projectId);

        Project project = getById(projectId);
        if (project == null) {
            throw new BusinessException("项目不存在，projectId: " + projectId);
        }

        String accessToken = UUID.randomUUID().toString().replace("-", "");
        String redisKey = TOKEN_PREFIX + accessToken;

        try {
            Map<String, Object> tokenPayload = new HashMap<>();
            tokenPayload.put("projectId", projectId);
            tokenPayload.put("sourcePath",
                    Paths.get(storageConfig.getSourcePath(projectId)).toAbsolutePath().normalize().toString());
            tokenPayload.put("outputPath",
                    Paths.get(storageConfig.getParsedPath(projectId)).toAbsolutePath().normalize().toString());

            ObjectMapper objectMapper = new ObjectMapper();
            String payloadJson = objectMapper.writeValueAsString(tokenPayload);

            redisTemplate.opsForValue().set(
                    redisKey,
                    payloadJson,
                    Duration.ofSeconds(TOKEN_EXPIRE_SECONDS));
            log.info("【SSE Token】Token 已存入 Redis (含路径载荷), key={}, ttl={}s", redisKey, TOKEN_EXPIRE_SECONDS);
        } catch (Exception e) {
            log.error("【SSE Token】Redis 写入失败或 JSON 序列化异常", e);
            throw new BusinessException("Token 生成失败，Redis 服务异常");
        }

        updateProjectStatus(projectId, (byte) 2, "准备解析中");

        String pythonSseUrl = "http://localhost:8001/api/v1/ai/stream-parse";

        log.info("【SSE Token】生成成功, projectId={}, token={}..., sseUrl={}",
                projectId, accessToken.substring(0, 8), pythonSseUrl);

        return TokenResponse.builder()
                .token(accessToken)
                .pythonSseUrl(pythonSseUrl)
                .expireSeconds(TOKEN_EXPIRE_SECONDS)
                .build();
    }

    @Override
    public void completeParse(Long projectId, CompleteRequestDTO dto) {
        log.info("========================================");
        log.info("【回调-开始】收到 Python 引擎完成回调");
        log.info("【回调-入参】projectId={}", projectId);
        log.info("【回调-入参】status={}", dto.getStatus());
        log.info("【回调-入参】filePath={}", dto.getFilePath());
        log.info("【回调-入参】fileList.size={}, chunkList.size={}, summaryList.size={}, faqList.size={}, termList.size={}",
                dto.getFileList() != null ? dto.getFileList().size() : "null",
                dto.getChunkList() != null ? dto.getChunkList().size() : "null",
                dto.getSummaryList() != null ? dto.getSummaryList().size() : "null",
                dto.getFaqList() != null ? dto.getFaqList().size() : "null",
                dto.getTermList() != null ? dto.getTermList().size() : "null");

        // 打印完整 DTO 内容（调试用）
        try {
            String dtoJson = new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(dto);
            log.info("【回调-入参】📥 完整 DTO JSON:\n{}", dtoJson);
        } catch (Exception e) {
            log.warn("【回调-入参】序列化 DTO 失败: {}", e.getMessage());
        }
        log.info("========================================");

        Project project = getById(projectId);
        if (project == null) {
            log.error("【回调-错误】项目不存在，projectId: {}", projectId);
            throw new BusinessException("项目不存在，无法完成回调");
        }

        log.info("【回调-查询】当前项目状态: status={}, documentPath={}",
                project.getStatus(), project.getDocumentPath());

        String filePath = dto.getFilePath();
        boolean filePathIsValid = filePath != null && !filePath.isEmpty()
                && !filePath.equals(".") && !filePath.equals("./")
                && Paths.get(filePath).isAbsolute()
                && Files.isRegularFile(Paths.get(filePath));

        if (filePathIsValid) {
            try {
                long fileSize = Files.size(Paths.get(filePath));
                log.info("【回调-文件】✅ 文档文件已确认存在: {} ({} bytes)", filePath, fileSize);
            } catch (Exception e) {
                log.warn("【回调-文件】⚠️ 获取文件大小失败: {}", e.getMessage());
            }

            project.setDocumentPath(filePath);
            boolean updateResult = updateById(project);

            if (updateResult) {
                log.info("【回调-落库】✅ 已将 documentPath 写入数据库: {}", filePath);
            } else {
                log.error("【回调-落库】❌ 数据库更新失败！documentPath={}", filePath);
            }
        } else {
            log.warn("【回调-文件】⚠️ filePath 无效或非文件: '{}', 使用默认 parsedPath", filePath);

            if ("success".equals(dto.getStatus())) {
                String defaultPath = storageConfig.getParsedPath(projectId) + "/tutorial.md";
                log.info("【回调-补救】使用默认路径: {}", defaultPath);
                project.setDocumentPath(defaultPath);
                updateById(project);
            }
        }

        if ("success".equals(dto.getStatus())) {
            updateProjectStatus(projectId, (byte) 3, "AI 解析完成");
            log.info("【回调-状态】✅ 项目状态已更新为: 完成(3), projectId={}", projectId);

            // 同时更新 ai_parse_task 的 doc_result_path，供文档读取接口使用
            AiParseTask task = aiParseTaskMapper.selectOne(
                    new LambdaQueryWrapper<AiParseTask>()
                            .eq(AiParseTask::getProjectId, projectId)
                            .orderByDesc(AiParseTask::getCreateTime)
                            .last("LIMIT 1"));
            if (task != null) {
                task.setStatus("SUCCESS");
                task.setProgress(100);
                task.setUpdateTime(LocalDateTime.now());

                String parsedPath = storageConfig.getParsedPath(projectId);
                task.setDocResultPath(parsedPath);
                log.info("【回调-任务】doc_result_path={}", parsedPath);

                aiParseTaskMapper.updateById(task);
                log.info("【回调-任务】✅ 已更新 ai_parse_task 状态为 SUCCESS, projectId={}", projectId);
            }

            // —— 声明文件映射变量（统一构建，后续复用） ——
            java.util.Map<String, Long> filePathToId = null;
            java.util.Map<String, Long> fileNameToId = null;

            // 保存源码文件列表到 project_file 表
            if (dto.getFileList() != null && !dto.getFileList().isEmpty()) {
                log.info("【回调-文件列表】收到 {} 个源码文件信息", dto.getFileList().size());

                // 先清理旧数据
                LambdaQueryWrapper<ProjectFile> deleteWrapper = new LambdaQueryWrapper<ProjectFile>()
                        .eq(ProjectFile::getProjectId, projectId);
                projectFileMapper.delete(deleteWrapper);
                log.info("【回调-文件列表】已清理项目旧的文件记录");

                // 批量插入新数据
                List<ProjectFile> projectFiles = dto.getFileList().stream()
                        .map(fileInfo -> {
                            ProjectFile projectFile = new ProjectFile();
                            projectFile.setProjectId(projectId);
                            projectFile.setFilePath(fileInfo.getFilePath());
                            projectFile.setRole(fileInfo.getRole());
                            projectFile.setImportanceLevel(fileInfo.getImportanceLevel());
                            projectFile.setCreatedAt(LocalDateTime.now());
                            return projectFile;
                        })
                        .collect(Collectors.toList());
                projectFileService.saveBatch(projectFiles, 500);
                log.info("【回调-文件列表】✅ 已批量保存 {} 个源码文件到 project_file 表", projectFiles.size());

                // —— 统一构建文件映射（chunk/summary/faq 复用，避免重复查库） ——
                filePathToId = buildFilePathToIdMap(projectId);
                fileNameToId = buildFileNameToIdMap(projectId);
                log.info("【回调-文件列表】🔍 filePathToId 映射: {}", filePathToId);
            } else {
                log.warn("【回调-文件列表】⚠️ 未收到文件列表信息，project_file 表将为空");
            }

            // —— 当 fileList 为空时（异常情况），后续块仍尝试从库中获取 ——
            if (filePathToId == null) {
                filePathToId = buildFilePathToIdMap(projectId);
                fileNameToId = buildFileNameToIdMap(projectId);
            }

            // 保存代码逻辑块列表到 file_chunk 表
            if (dto.getChunkList() != null && !dto.getChunkList().isEmpty()) {
                log.info("【回调-代码块列表】收到 {} 个代码逻辑块信息", dto.getChunkList().size());

                // 复用已构建的文件映射
                log.info("【回调-代码块列表】filePathToId 映射: {}", filePathToId);
                if (!dto.getChunkList().isEmpty()) {
                    log.info("【回调-代码块列表】chunkList filePath 样本: {}", dto.getChunkList().get(0).getFilePath());
                }

                // 先清理该项目所有文件的旧 chunk 数据
                if (!filePathToId.isEmpty()) {
                    LambdaQueryWrapper<FileChunk> deleteChunkWrapper = new LambdaQueryWrapper<FileChunk>()
                            .in(FileChunk::getFileId, filePathToId.values());
                    fileChunkMapper.delete(deleteChunkWrapper);
                    log.info("【回调-代码块列表】已清理项目旧的代码块记录");
                }

                // 批量插入新数据
                List<FileChunk> batchChunks = new java.util.ArrayList<>();
                int fuzzyMatched = 0;
                for (CompleteRequestDTO.ChunkInfo chunkInfo : dto.getChunkList()) {
                    Long fileId = resolveFileId(chunkInfo.getFilePath(), filePathToId, fileNameToId);
                    if (fileId == null) {
                        log.warn("【回调-代码块列表】跳过无对应文件的 chunk: filePath={}, filePathToId keys={}", chunkInfo.getFilePath(),
                                filePathToId.keySet());
                        continue;
                    }
                    if (!filePathToId.containsKey(chunkInfo.getFilePath())) {
                        fuzzyMatched++;
                    }

                    FileChunk fileChunk = new FileChunk();
                    fileChunk.setFileId(fileId);
                    fileChunk.setChunkTitle(chunkInfo.getChunkTitle());
                    fileChunk.setExplanation(chunkInfo.getExplanation());
                    fileChunk.setStartLine(chunkInfo.getStartLine());
                    fileChunk.setEndLine(chunkInfo.getEndLine());
                    fileChunk.setBeginnerTrap(chunkInfo.getBeginnerTrap());
                    fileChunk.setIsCoreLogic(chunkInfo.getIsCoreLogic() != null ? chunkInfo.getIsCoreLogic() : true);
                    fileChunk.setCreatedAt(LocalDateTime.now());
                    batchChunks.add(fileChunk);
                }
                if (!batchChunks.isEmpty()) {
                    fileChunkService.saveBatch(batchChunks, 500);
                }
                log.info("【回调-代码块列表】✅ 已批量保存 {} 个代码逻辑块到 file_chunk 表 (模糊匹配: {})", batchChunks.size(), fuzzyMatched);
            } else {
                log.warn("【回调-代码块列表】⚠️ 未收到代码块列表信息，file_chunk 表将为空");
            }

            // 保存文件概要到 file_summary 表
            if (dto.getSummaryList() != null && !dto.getSummaryList().isEmpty()) {
                log.info("【回调-文件概要】收到 {} 个文件概要信息", dto.getSummaryList().size());

                // 复用已构建的文件映射

                // 清理旧数据
                java.util.Collection<Long> allFileIds = filePathToId.values();
                if (!allFileIds.isEmpty()) {
                    LambdaQueryWrapper<FileSummary> deleteSummaryWrapper = new LambdaQueryWrapper<FileSummary>()
                            .in(FileSummary::getFileId, allFileIds);
                    fileSummaryMapper.delete(deleteSummaryWrapper);
                }

                int savedSummaries = 0;
                List<FileSummary> batchSummaries = new java.util.ArrayList<>();
                for (CompleteRequestDTO.FileSummaryInfo summaryInfo : dto.getSummaryList()) {
                    Long fileId = resolveFileId(summaryInfo.getFilePath(), filePathToId, fileNameToId);
                    if (fileId == null) {
                        log.warn("【回调-文件概要】跳过无对应文件的 summary: filePath={}, filePathToId keys={}",
                                summaryInfo.getFilePath(), filePathToId.keySet());
                        continue;
                    }

                    FileSummary fileSummary = new FileSummary();
                    fileSummary.setFileId(fileId);
                    fileSummary.setModuleName(summaryInfo.getModuleName());
                    fileSummary.setOneLineSummary(summaryInfo.getOneLineSummary());
                    fileSummary.setLifeAnalogy(summaryInfo.getLifeAnalogy());
                    fileSummary.setCreatedAt(LocalDateTime.now());
                    batchSummaries.add(fileSummary);
                    savedSummaries++;
                }
                if (!batchSummaries.isEmpty()) {
                    fileSummaryService.saveBatch(batchSummaries, 500);
                }
                log.info("【回调-文件概要】✅ 已批量保存 {} 个文件概要到 file_summary 表", savedSummaries);
            } else {
                log.warn("【回调-文件概要】⚠️ 未收到文件概要信息，file_summary 表将为空");
            }

            // 保存文件 FAQ 到 file_faq 表
            if (dto.getFaqList() != null && !dto.getFaqList().isEmpty()) {
                log.info("【回调-文件FAQ】收到 {} 条 FAQ 信息", dto.getFaqList().size());

                // 复用已构建的文件映射

                // 清理旧数据
                java.util.Collection<Long> allFileIds = filePathToId.values();
                if (!allFileIds.isEmpty()) {
                    LambdaQueryWrapper<FileFaq> deleteFaqWrapper = new LambdaQueryWrapper<FileFaq>()
                            .in(FileFaq::getFileId, allFileIds);
                    fileFaqMapper.delete(deleteFaqWrapper);
                }

                int savedFaqs = 0;
                List<FileFaq> batchFaqs = new java.util.ArrayList<>();
                for (CompleteRequestDTO.FileFaqInfo faqInfo : dto.getFaqList()) {
                    Long fileId = resolveFileId(faqInfo.getFilePath(), filePathToId, fileNameToId);
                    if (fileId == null) {
                        log.warn("【回调-文件FAQ】跳过无对应文件的 faq: filePath={}, filePathToId keys={}", faqInfo.getFilePath(),
                                filePathToId.keySet());
                        continue;
                    }

                    FileFaq fileFaq = new FileFaq();
                    fileFaq.setFileId(fileId);
                    fileFaq.setQuestion(faqInfo.getQuestion());
                    fileFaq.setAnswer(faqInfo.getAnswer());
                    fileFaq.setCreatedAt(LocalDateTime.now());
                    batchFaqs.add(fileFaq);
                    savedFaqs++;
                }
                if (!batchFaqs.isEmpty()) {
                    fileFaqService.saveBatch(batchFaqs, 500);
                }
                log.info("【回调-文件FAQ】✅ 已批量保存 {} 条 FAQ 到 file_faq 表", savedFaqs);
            } else {
                log.warn("【回调-文件FAQ】⚠️ 未收到 FAQ 信息，file_faq 表将为空");
            }

            // 保存术语字典到 term_dictionary 表
            if (dto.getTermList() != null && !dto.getTermList().isEmpty()) {
                log.info("【回调-术语字典】收到 {} 条术语信息", dto.getTermList().size());

                // 按需查库：只查询 DTO 中实际出现的术语，避免全表扫描
                java.util.Set<String> keywords = dto.getTermList().stream()
                        .map(CompleteRequestDTO.TermInfo::getTermKeyword)
                        .filter(k -> k != null && !k.isBlank())
                        .collect(Collectors.toSet());
                List<TermDictionary> existingTerms = keywords.isEmpty()
                        ? java.util.Collections.emptyList()
                        : termDictionaryMapper.selectList(
                                new LambdaQueryWrapper<TermDictionary>()
                                        .in(TermDictionary::getTermKeyword, keywords));
                java.util.Map<String, TermDictionary> existingTermMap = existingTerms.stream()
                        .collect(Collectors.toMap(TermDictionary::getTermKeyword, t -> t, (a, b) -> a));

                List<TermDictionary> batchInserts = new java.util.ArrayList<>();
                List<TermDictionary> batchUpdates = new java.util.ArrayList<>();

                for (CompleteRequestDTO.TermInfo termInfo : dto.getTermList()) {
                    if (termInfo.getTermKeyword() == null || termInfo.getTermKeyword().isBlank()) {
                        continue;
                    }

                    // ── 一致性仲裁日志（仅在 action 字段存在时打印） ──
                    if (termInfo.getAction() != null) {
                        log.info("【一致仲裁】术语='{}' 动作={} 别名映射={}",
                                termInfo.getTermKeyword(),
                                termInfo.getAction(),
                                termInfo.getDisambiguatedAliases() != null
                                        ? termInfo.getDisambiguatedAliases() : "无");
                    }

                    TermDictionary existing = existingTermMap.get(termInfo.getTermKeyword());
                    if (existing != null) {
                        existing.setDefinition(termInfo.getDefinition());
                        if (termInfo.getAction() != null) {
                            existing.setAction(termInfo.getAction());
                        }
                        if (termInfo.getDisambiguatedAliases() != null) {
                            existing.setDisambiguatedAliases(termInfo.getDisambiguatedAliases());
                        }
                        batchUpdates.add(existing);
                    } else {
                        TermDictionary term = new TermDictionary();
                        term.setTermKeyword(termInfo.getTermKeyword());
                        term.setDefinition(termInfo.getDefinition());
                        term.setAction(termInfo.getAction());
                        term.setDisambiguatedAliases(termInfo.getDisambiguatedAliases());
                        term.setCreatedAt(LocalDateTime.now());
                        batchInserts.add(term);
                        existingTermMap.put(termInfo.getTermKeyword(), term);
                    }
                }

                int savedTerms = batchInserts.size() + batchUpdates.size();
                if (!batchInserts.isEmpty()) {
                    termDictionaryService.saveBatch(batchInserts, 500);
                }
                if (!batchUpdates.isEmpty()) {
                    termDictionaryService.updateBatchById(batchUpdates, 500);
                }
                log.info("【回调-术语字典】✅ 已批量保存 {} 条术语到 term_dictionary 表 (新增: {}, 更新: {})",
                        savedTerms, batchInserts.size(), batchUpdates.size());
            } else {
                log.warn("【回调-术语字典】⚠️ 未收到术语信息，term_dictionary 表将为空");
            }

            // 生成 Markdown 文档到 parsed 目录，供前端文档树和全局总览加载
            try {
                Path parsedDir = Paths.get(storageConfig.getParsedPath(projectId)).toAbsolutePath().normalize();
                Files.createDirectories(parsedDir);

                StringBuilder md = new StringBuilder();
                md.append("# 项目全局总览\n\n");

                if (dto.getSummaryList() != null && !dto.getSummaryList().isEmpty()) {
                    md.append("## 模块概览\n\n");
                    for (CompleteRequestDTO.FileSummaryInfo s : dto.getSummaryList()) {
                        md.append("### ").append(s.getModuleName() != null ? s.getModuleName() : "未知模块").append("\n\n");
                        if (s.getOneLineSummary() != null) {
                            md.append("**一句话概括**: ").append(s.getOneLineSummary()).append("\n\n");
                        }
                        if (s.getLifeAnalogy() != null) {
                            md.append("**生活类比**: ").append(s.getLifeAnalogy()).append("\n\n");
                        }
                        if (s.getFilePath() != null) {
                            md.append("**文件**: `").append(s.getFilePath()).append("`\n\n");
                        }
                    }
                }

                if (dto.getTermList() != null && !dto.getTermList().isEmpty()) {
                    md.append("## 术语字典\n\n");
                    md.append("| 术语 | 定义 |\n");
                    md.append("|------|------|\n");
                    for (CompleteRequestDTO.TermInfo t : dto.getTermList()) {
                        md.append("| ").append(t.getTermKeyword() != null ? t.getTermKeyword() : "").append(" | ")
                                .append(t.getDefinition() != null ? t.getDefinition() : "").append(" |\n");
                    }
                    md.append("\n");
                }

                if (dto.getFaqList() != null && !dto.getFaqList().isEmpty()) {
                    md.append("## 常见问题\n\n");
                    for (CompleteRequestDTO.FileFaqInfo faq : dto.getFaqList()) {
                        md.append("### ").append(faq.getQuestion() != null ? faq.getQuestion() : "问题").append("\n\n");
                        md.append(faq.getAnswer() != null ? faq.getAnswer() : "").append("\n\n");
                    }
                }

                Path overviewFile = parsedDir.resolve("00_Project_Overview.md");
                Files.writeString(overviewFile, md.toString());
                log.info("【回调-文档】✅ 已生成全局总览文档: {}", overviewFile);
            } catch (Exception e) {
                log.warn("【回调-文档】⚠️ 生成 Markdown 文档失败（不影响核心数据）: {}", e.getMessage());
            }
        } else {
            String failReason = dto.getErrorMessage() != null ? dto.getErrorMessage() : "AI 解析失败";
            updateProjectStatus(projectId, (byte) 4, failReason);
            log.warn("【回调-状态】❌ 项目状态已更新为: 失败(4), projectId={}, reason={}", projectId, failReason);
        }

        log.info("========================================");
        log.info("【回调-结束】数据库状态更新完毕, projectId={}", projectId);
        log.info("【回调-汇总】fileList={}, chunkList={}, summaryList={}, faqList={}, termList={}",
                dto.getFileList() != null ? dto.getFileList().size() : 0,
                dto.getChunkList() != null ? dto.getChunkList().size() : 0,
                dto.getSummaryList() != null ? dto.getSummaryList().size() : 0,
                dto.getFaqList() != null ? dto.getFaqList().size() : 0,
                dto.getTermList() != null ? dto.getTermList().size() : 0);
        log.info("========================================");
    }

    @Override
    public List<ProjectListItem> getProjectList() {
        log.info("获取项目列表");
        List<Project> projects = list(new QueryWrapper<Project>().orderByDesc("created_at"));
        return projects.stream()
                .map(p -> ProjectListItem.builder()
                        .id(p.getId())
                        .projectName(p.getProjectName())
                        .sourceType(p.getSourceType())
                        .status(p.getStatus())
                        .techStack(p.getTechStack())
                        .summary(p.getSummary())
                        .createdAt(p.getCreatedAt())
                        .updatedAt(p.getUpdatedAt())
                        .build())
                .collect(java.util.stream.Collectors.toList());
    }

    private java.util.Map<String, Long> buildFilePathToIdMap(Long projectId) {
        java.util.Map<String, Long> filePathToId = new HashMap<>();
        LambdaQueryWrapper<ProjectFile> wrapper = new LambdaQueryWrapper<ProjectFile>()
                .eq(ProjectFile::getProjectId, projectId);
        for (ProjectFile pf : projectFileMapper.selectList(wrapper)) {
            filePathToId.put(pf.getFilePath(), pf.getId());
        }
        return filePathToId;
    }

    private java.util.Map<String, Long> buildFileNameToIdMap(Long projectId) {
        java.util.Map<String, Long> fileNameToId = new HashMap<>();
        LambdaQueryWrapper<ProjectFile> wrapper = new LambdaQueryWrapper<ProjectFile>()
                .eq(ProjectFile::getProjectId, projectId);
        for (ProjectFile pf : projectFileMapper.selectList(wrapper)) {
            String fileName = pf.getFilePath().contains("/")
                    ? pf.getFilePath().substring(pf.getFilePath().lastIndexOf("/") + 1)
                    : pf.getFilePath();
            fileNameToId.put(fileName, pf.getId());
        }
        return fileNameToId;
    }

    private Long resolveFileId(String chunkFilePath, java.util.Map<String, Long> filePathToId,
            java.util.Map<String, Long> fileNameToId) {
        Long fileId = filePathToId.get(chunkFilePath);
        if (fileId != null) {
            return fileId;
        }
        if (chunkFilePath != null && !chunkFilePath.isEmpty()) {
            String fileName = chunkFilePath.contains("/")
                    ? chunkFilePath.substring(chunkFilePath.lastIndexOf("/") + 1)
                    : chunkFilePath;
            fileId = fileNameToId.get(fileName);
        }
        return fileId;
    }

    @Override
    public void deleteProject(Long projectId) {
        Project project = getById(projectId);
        if (project == null) {
            throw new BusinessException("项目不存在");
        }

        String projectPath = storageConfig.getProjectPath(projectId);
        try {
            Path path = Paths.get(projectPath);
            if (Files.exists(path)) {
                deleteDirectory(path.toFile());
                log.info("[删除] 已删除项目磁盘文件: {}", path);
            }
        } catch (Exception e) {
            log.warn("[删除] 删除项目磁盘文件失败: {}", e.getMessage());
        }

        aiParseTaskMapper.delete(
                new LambdaQueryWrapper<AiParseTask>().eq(AiParseTask::getProjectId, projectId));
        removeById(projectId);
        log.info("[删除] 已删除项目记录, projectId={}", projectId);
    }
}