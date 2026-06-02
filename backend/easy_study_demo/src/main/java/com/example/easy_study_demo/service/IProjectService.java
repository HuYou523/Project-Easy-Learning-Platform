package com.example.easy_study_demo.service;

import com.example.easy_study_demo.dto.request.CompleteRequestDTO;
import com.example.easy_study_demo.dto.response.ProjectListItem;
import com.example.easy_study_demo.dto.response.TaskProgressResponse;
import com.example.easy_study_demo.dto.response.TokenResponse;
import com.example.easy_study_demo.entity.Project;
import com.baomidou.mybatisplus.extension.service.IService;
import com.example.easy_study_demo.dto.request.ProjectSubmitDTO;
import com.example.easy_study_demo.dto.response.ProjectImportResponse;
import org.springframework.web.multipart.MultipartFile;

import java.util.List;

public interface IProjectService extends IService<Project> {
    ProjectImportResponse importFromGitHub(ProjectSubmitDTO dto, Boolean force, String action);

    ProjectImportResponse importFromZip(MultipartFile zipFile, Boolean force, String action);

    String normalizeProject(String localPath, Long projectId);

    void triggerAiAnalysis(Long projectId, String sourcePath, String action);

    TokenResponse generateSseToken(Long projectId);

    void completeParse(Long projectId, CompleteRequestDTO dto);

    TaskProgressResponse queryProgress(Long projectId);

    List<ProjectListItem> getProjectList();

    void deleteProject(Long projectId);
}
