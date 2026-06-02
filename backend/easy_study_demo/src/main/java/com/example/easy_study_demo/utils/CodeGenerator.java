package com.example.easy_study_demo.utils;

import com.baomidou.mybatisplus.generator.FastAutoGenerator;
import com.baomidou.mybatisplus.generator.config.OutputFile;
import com.baomidou.mybatisplus.generator.config.rules.DbColumnType;
import com.baomidou.mybatisplus.generator.engine.FreemarkerTemplateEngine;

import java.sql.Types;
import java.util.Collections;

public class CodeGenerator {
    public static void main(String[] args) {
        // 1. 数据库连接信息 (请确保这里的密码和你 docker-compose.yml 里设的一致)
        String url = "jdbc:mysql://localhost:3307/easy_read_db?useUnicode=true&characterEncoding=utf8&useSSL=false&serverTimezone=Asia/Shanghai";
        String username = "root";
        String password = "123456"; // ⚠️ 修改为你的真实密码

        FastAutoGenerator.create(url, username, password)
                // 2. 全局配置
                .globalConfig(builder -> {
                    builder.author("Developer") // 设置作者名
                            .enableSpringdoc() // 开启 Swagger 模式 (因为我们引入了 Knife4j)
                            .outputDir(System.getProperty("user.dir") + "/src/main/java"); // 指定生成的 Java 文件输出目录
                })
                // 3. 包配置 (对齐你的项目包名)
                .packageConfig(builder -> {
                    builder.parent("com.example.easy_study_demo") // 父包名
                            .entity("entity")
                            .mapper("mapper")
                            .service("service")
                            .serviceImpl("service.impl")
                            .controller("controller")
                            // 指定 Mapper XML 文件的输出目录
                            .pathInfo(Collections.singletonMap(OutputFile.xml, System.getProperty("user.dir") + "/src/main/resources/mapper"));
                })
                // 4. 策略配置 (核心)
                .strategyConfig(builder -> {
                    builder.addInclude("project", "project_file", "file_chunk", "term_dictionary", "user_progress") // 填入我们要生成的 5 张表
                            .addTablePrefix("t_", "c_") // 如果你的表有前缀，可以去前缀（我们这里没有，写了也没影响）
                            // 实体类策略
                            .entityBuilder()
                            .enableLombok() // 自动给实体类加 @Data 注解
                            .enableTableFieldAnnotation() // 自动生成字段注解
                            // Controller 策略
                            .controllerBuilder()
                            .enableRestStyle() // 自动给 Controller 加 @RestController
                            // Mapper 策略
                            .mapperBuilder()
                            .enableMapperAnnotation(); // 自动给 Mapper 加 @Mapper 注解
                })
                // 5. 指定模板引擎 (我们刚才引入了 Freemarker)
                .templateEngine(new FreemarkerTemplateEngine())
                .execute(); // 点火执行！
    }
}