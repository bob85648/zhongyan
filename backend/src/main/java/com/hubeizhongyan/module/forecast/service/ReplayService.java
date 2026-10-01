package com.hubeizhongyan.module.forecast.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hubeizhongyan.common.exception.BusinessException;
import java.io.IOException;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.*;
import org.springframework.stereotype.Service;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.client.RestTemplate;
import org.springframework.web.multipart.MultipartFile;

/** 回放结果独立保存于 Python 服务，不写入生产分析库或训练归档。 */
@Service
public class ReplayService {
    private final ObjectMapper mapper = new ObjectMapper();
    private final RestTemplate client = new RestTemplateBuilder()
        .setConnectTimeout(Duration.ofSeconds(5)).setReadTimeout(Duration.ofSeconds(120)).build();
    @Value("${app.ml-service.base-url:http://localhost:8001}")
    private String baseUrl;

    public JsonNode request(String path, JsonNode payload) {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        try {
            String body = client.exchange(baseUrl + "/replays" + path,
                payload == null ? HttpMethod.GET : HttpMethod.POST,
                new HttpEntity<>(payload == null ? null : payload.toString(), headers), String.class).getBody();
            return mapper.readTree(body);
        } catch (Exception exc) { throw failure(exc); }
    }

    public JsonNode upload(MultipartFile file) {
        if (file.isEmpty() || file.getSize() > 30L * 1024 * 1024) {
            throw new BusinessException("请选择不超过 30 MB 的 Excel 文件");
        }
        try {
            ByteArrayResource resource = new ByteArrayResource(file.getBytes()) {
                @Override public String getFilename() { return file.getOriginalFilename(); }
            };
            var body = new LinkedMultiValueMap<String, Object>();
            body.add("file", resource);
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.MULTIPART_FORM_DATA);
            return mapper.readTree(client.postForObject(baseUrl + "/replays/inputs",
                new HttpEntity<>(body, headers), String.class));
        } catch (Exception exc) { throw failure(exc); }
    }

    public byte[] report(String id) {
        try { return client.getForObject(baseUrl + "/replays/" + id + "/report", byte[].class); }
        catch (Exception exc) { throw failure(exc); }
    }

    private BusinessException failure(Exception exc) {
        if (exc instanceof RestClientResponseException response) {
            try {
                JsonNode detail = mapper.readTree(response.getResponseBodyAsString()).path("detail");
                return new BusinessException(detail.isTextual() ? detail.asText() : "回放参数不符合要求");
            } catch (IOException ignored) { /* 非 JSON 响应使用统一消息 */ }
        }
        return new BusinessException("回放服务暂不可用：" + exc.getMessage());
    }
}
