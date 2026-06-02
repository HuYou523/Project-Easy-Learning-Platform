package com.example.easy_study_demo.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.example.easy_study_demo.common.exception.BusinessException;
import com.example.easy_study_demo.config.ProjectStorageConfig;
import com.example.easy_study_demo.dto.response.FileDetailResponse;
import com.example.easy_study_demo.dto.response.FileDetailResponse.ChunkItem;
import com.example.easy_study_demo.dto.response.FileDetailResponse.FaqItem;
import com.example.easy_study_demo.dto.response.FileDetailResponse.SummaryInfo;
import com.example.easy_study_demo.dto.response.FileWorkspaceDetailDTO;
import com.example.easy_study_demo.dto.response.FileWorkspaceDetailDTO.FileChunkItem;
import com.example.easy_study_demo.dto.response.FileWorkspaceDetailDTO.FileFaqItem;
import com.example.easy_study_demo.dto.response.FileWorkspaceDetailDTO.FileSummaryItem;
import com.example.easy_study_demo.dto.response.WorkspaceInitResponseDTO;
import com.example.easy_study_demo.dto.response.WorkspaceInitResponseDTO.FileNodeDTO;
import com.example.easy_study_demo.entity.FileChunk;
import com.example.easy_study_demo.entity.FileFaq;
import com.example.easy_study_demo.entity.FileSummary;
import com.example.easy_study_demo.entity.Project;
import com.example.easy_study_demo.entity.ProjectFile;
import com.example.easy_study_demo.mapper.FileChunkMapper;
import com.example.easy_study_demo.mapper.FileFaqMapper;
import com.example.easy_study_demo.mapper.FileSummaryMapper;
import com.example.easy_study_demo.mapper.ProjectFileMapper;
import com.example.easy_study_demo.mapper.ProjectMapper;
import com.example.easy_study_demo.service.IProjectFileService;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Collections;
import java.util.List;
import java.util.stream.Collectors;

@Slf4j
@Service
@RequiredArgsConstructor
public class ProjectFileServiceImpl extends ServiceImpl<ProjectFileMapper, ProjectFile> implements IProjectFileService {

    private final ProjectStorageConfig storageConfig;
    private final ProjectMapper projectMapper;
    private final FileChunkMapper fileChunkMapper;
    private final FileSummaryMapper fileSummaryMapper;
    private final FileFaqMapper fileFaqMapper;

    @Override
    public FileDetailResponse getFileDetail(Long projectId, String filePath) {
        LambdaQueryWrapper<ProjectFile> pfWrapper = new LambdaQueryWrapper<ProjectFile>()
                .eq(ProjectFile::getProjectId, projectId)
                .eq(ProjectFile::getFilePath, filePath);
        ProjectFile projectFile = getBaseMapper().selectOne(pfWrapper);
        if (projectFile == null) {
            log.warn("[FileDetail] project_file 表中无记录，尝试扫描磁盘: projectId={}, filePath={}", projectId, filePath);
            projectFile = scanAndFindFile(projectId, filePath);
        }

        Long fileId = projectFile.getId();

        String fullSourceCode = readSourceCodeFromDisk(projectId, filePath);

        SummaryInfo summaryInfo = buildSummaryInfo(fileId);

        List<ChunkItem> chunks = buildChunkItems(fileId);

        List<FaqItem> faqs = buildFaqItems(fileId);

        return FileDetailResponse.builder()
                .filePath(filePath)
                .fullSourceCode(fullSourceCode)
                .summaryInfo(summaryInfo)
                .chunks(chunks)
                .faqs(faqs)
                .build();
    }

    private ProjectFile scanAndFindFile(Long projectId, String filePath) {
        String sourcePath = storageConfig.getSourcePath(projectId);
        Path sourceDir = Paths.get(sourcePath).toAbsolutePath().normalize();

        if (!Files.exists(sourceDir) || !Files.isDirectory(sourceDir)) {
            throw new BusinessException("源码目录不存在: projectId=" + projectId);
        }

        Path targetFile = sourceDir.resolve(filePath).toAbsolutePath().normalize();
        if (!Files.exists(targetFile)) {
            throw new BusinessException("文件不存在: projectId=" + projectId + ", filePath=" + filePath);
        }

        ProjectFile projectFile = new ProjectFile();
        projectFile.setProjectId(projectId);
        projectFile.setFilePath(filePath);
        projectFile.setRole("核心模块");
        projectFile.setImportanceLevel("中");
        projectFile.setCreatedAt(java.time.LocalDateTime.now());
        save(projectFile);

        log.info("[FileDetail] 自动补录文件记录: fileId={}, filePath={}", projectFile.getId(), filePath);
        return projectFile;
    }

    private String readSourceCodeFromDisk(Long projectId, String filePath) {
        String sourcePath = storageConfig.getSourcePath(projectId);
        Path fullPath = Paths.get(sourcePath, filePath).toAbsolutePath().normalize();

        if (!Files.exists(fullPath)) {
            log.warn("[FileDetail] 源码文件不存在: {}", fullPath);
            return "";
        }

        try {
            return Files.readString(fullPath);
        } catch (IOException e) {
            log.error("[FileDetail] 读取源码文件失败: {}", fullPath, e);
            return "";
        }
    }

    private SummaryInfo buildSummaryInfo(Long fileId) {
        try {
            LambdaQueryWrapper<FileSummary> wrapper = new LambdaQueryWrapper<FileSummary>()
                    .eq(FileSummary::getFileId, fileId);
            FileSummary summary = fileSummaryMapper.selectOne(wrapper);

            if (summary == null) {
                return null;
            }

            return SummaryInfo.builder()
                    .moduleName(summary.getModuleName())
                    .oneLineSummary(summary.getOneLineSummary())
                    .lifeAnalogy(summary.getLifeAnalogy())
                    .build();
        } catch (Exception e) {
            log.warn("[FileDetail] 查询文件概要失败（表可能不存在）: fileId={}, error={}", fileId, e.getMessage());
            return null;
        }
    }

    private List<ChunkItem> buildChunkItems(Long fileId) {
        try {
            LambdaQueryWrapper<FileChunk> wrapper = new LambdaQueryWrapper<FileChunk>()
                    .eq(FileChunk::getFileId, fileId)
                    .orderByAsc(FileChunk::getStartLine);
            List<FileChunk> fileChunks = fileChunkMapper.selectList(wrapper);

            return fileChunks.stream()
                    .map(fc -> ChunkItem.builder()
                            .id(fc.getId())
                            .chunkTitle(fc.getChunkTitle())
                            .explanation(fc.getExplanation())
                            .startLine(fc.getStartLine())
                            .endLine(fc.getEndLine())
                            .beginnerTrap(fc.getBeginnerTrap())
                            .isCoreLogic(fc.getIsCoreLogic())
                            .build())
                    .collect(Collectors.toList());
        } catch (Exception e) {
            log.warn("[FileDetail] 查询代码块失败（表或字段可能不存在）: fileId={}, error={}", fileId, e.getMessage());
            return Collections.emptyList();
        }
    }

    private List<FaqItem> buildFaqItems(Long fileId) {
        try {
            LambdaQueryWrapper<FileFaq> wrapper = new LambdaQueryWrapper<FileFaq>()
                    .eq(FileFaq::getFileId, fileId)
                    .orderByAsc(FileFaq::getId);
            List<FileFaq> faqList = fileFaqMapper.selectList(wrapper);

            return faqList.stream()
                    .map(faq -> FaqItem.builder()
                            .question(faq.getQuestion())
                            .answer(faq.getAnswer())
                            .build())
                    .collect(Collectors.toList());
        } catch (Exception e) {
            log.warn("[FileDetail] 查询 FAQ 失败（表可能不存在）: fileId={}, error={}", fileId, e.getMessage());
            return Collections.emptyList();
        }
    }

    @Override
    public WorkspaceInitResponseDTO getWorkspaceInitData(Long projectId) {
        log.info("[WorkspaceInit] 开始聚合工作区初始化数据, projectId={}", projectId);

        Project project = projectMapper.selectById(projectId);
        if (project == null) {
            throw new BusinessException("项目不存在: projectId=" + projectId);
        }

        String globalOverview = readGlobalOverview(projectId);

        LambdaQueryWrapper<ProjectFile> fileWrapper = new LambdaQueryWrapper<ProjectFile>()
                .eq(ProjectFile::getProjectId, projectId)
                .orderByDesc(ProjectFile::getImportanceLevel)
                .orderByAsc(ProjectFile::getFilePath);
        List<ProjectFile> files = list(fileWrapper);

        List<FileNodeDTO> fileList = files.stream()
                .map(pf -> FileNodeDTO.builder()
                        .fileId(pf.getId())
                        .filePath(pf.getFilePath())
                        .fileName(extractFileName(pf.getFilePath()))
                        .role(pf.getRole())
                        .importanceLevel(pf.getImportanceLevel())
                        .build())
                .collect(Collectors.toList());

        log.info("[WorkspaceInit] 聚合完成, 文件数={}, 全局总览长度={}", fileList.size(),
                globalOverview != null ? globalOverview.length() : 0);

        return WorkspaceInitResponseDTO.builder()
                .projectId(project.getId())
                .projectName(project.getProjectName())
                .techStack(project.getTechStack())
                .summary(project.getSummary())
                .globalOverview(globalOverview)
                .fileList(fileList)
                .build();
    }

    @Override
    public FileWorkspaceDetailDTO getFileWorkspaceDetail(Long projectId, Long fileId) {
        log.info("[FileWorkspaceDetail] 开始聚合文件工作区详情, projectId={}, fileId={}", projectId, fileId);

        ProjectFile projectFile = getBaseMapper().selectById(fileId);
        if (projectFile == null || !projectFile.getProjectId().equals(projectId)) {
            throw new BusinessException("文件不存在或不属于该项目: fileId=" + fileId);
        }

        String sourceCode = readSourceCodeFromDisk(projectId, projectFile.getFilePath());

        List<FileSummaryItem> summaries = buildWorkspaceSummaryItems(fileId);

        List<FileChunkItem> chunks = buildWorkspaceChunkItems(fileId);

        List<FileFaqItem> faqs = buildWorkspaceFaqItems(fileId);

        log.info("[FileWorkspaceDetail] 聚合完成, chunks={}, faqs={}", chunks.size(), faqs.size());

        return FileWorkspaceDetailDTO.builder()
                .fileId(fileId)
                .filePath(projectFile.getFilePath())
                .sourceCode(sourceCode)
                .summaries(summaries)
                .chunks(chunks)
                .faqs(faqs)
                .build();
    }

    private String readGlobalOverview(Long projectId) {
        Path overviewPath = Paths.get(storageConfig.getParsedPath(projectId), "00_Project_Overview.md")
                .toAbsolutePath().normalize();

        if (!Files.exists(overviewPath)) {
            log.info("[WorkspaceInit] 全局总览文件不存在: {}", overviewPath);
            return null;
        }

        try {
            return Files.readString(overviewPath);
        } catch (IOException e) {
            log.warn("[WorkspaceInit] 读取全局总览失败: {}", overviewPath, e);
            return null;
        }
    }

    private String extractFileName(String filePath) {
        if (filePath == null || filePath.isEmpty()) return "";
        int lastSlash = filePath.lastIndexOf('/');
        return lastSlash >= 0 ? filePath.substring(lastSlash + 1) : filePath;
    }

    private List<FileSummaryItem> buildWorkspaceSummaryItems(Long fileId) {
        try {
            LambdaQueryWrapper<FileSummary> wrapper = new LambdaQueryWrapper<FileSummary>()
                    .eq(FileSummary::getFileId, fileId);
            List<FileSummary> summaries = fileSummaryMapper.selectList(wrapper);

            return summaries.stream()
                    .map(s -> FileSummaryItem.builder()
                            .moduleName(s.getModuleName())
                            .oneLineSummary(s.getOneLineSummary())
                            .lifeAnalogy(s.getLifeAnalogy())
                            .build())
                    .collect(Collectors.toList());
        } catch (Exception e) {
            log.warn("[FileWorkspaceDetail] 查询文件概要失败: fileId={}, error={}", fileId, e.getMessage());
            return Collections.emptyList();
        }
    }

    private List<FileChunkItem> buildWorkspaceChunkItems(Long fileId) {
        try {
            LambdaQueryWrapper<FileChunk> wrapper = new LambdaQueryWrapper<FileChunk>()
                    .eq(FileChunk::getFileId, fileId)
                    .orderByAsc(FileChunk::getStartLine);
            List<FileChunk> fileChunks = fileChunkMapper.selectList(wrapper);

            return fileChunks.stream()
                    .map(fc -> FileChunkItem.builder()
                            .id(fc.getId())
                            .chunkTitle(fc.getChunkTitle())
                            .explanation(fc.getExplanation())
                            .startLine(fc.getStartLine())
                            .endLine(fc.getEndLine())
                            .beginnerTrap(fc.getBeginnerTrap())
                            .isCoreLogic(fc.getIsCoreLogic())
                            .build())
                    .collect(Collectors.toList());
        } catch (Exception e) {
            log.warn("[FileWorkspaceDetail] 查询代码块失败: fileId={}, error={}", fileId, e.getMessage());
            return Collections.emptyList();
        }
    }

    private List<FileFaqItem> buildWorkspaceFaqItems(Long fileId) {
        try {
            LambdaQueryWrapper<FileFaq> wrapper = new LambdaQueryWrapper<FileFaq>()
                    .eq(FileFaq::getFileId, fileId)
                    .orderByAsc(FileFaq::getId);
            List<FileFaq> faqList = fileFaqMapper.selectList(wrapper);

            return faqList.stream()
                    .map(faq -> FileFaqItem.builder()
                            .question(faq.getQuestion())
                            .answer(faq.getAnswer())
                            .build())
                    .collect(Collectors.toList());
        } catch (Exception e) {
            log.warn("[FileWorkspaceDetail] 查询 FAQ 失败: fileId={}, error={}", fileId, e.getMessage());
            return Collections.emptyList();
        }
    }
}
