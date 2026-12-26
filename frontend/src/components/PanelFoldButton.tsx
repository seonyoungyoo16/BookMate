/** 넓은 화면에서 오른쪽 패널을 접는 버튼. 좁은 화면에서는 닫기(×)가 대신한다. */
export default function PanelFoldButton({ onFold }: { onFold: () => void }) {
  return (
    <button type="button" className="panel-fold" onClick={onFold} aria-label="패널 접기" title="패널 접기">
      <svg viewBox="0 0 20 20" aria-hidden="true">
        <rect x="2.5" y="3.5" width="15" height="13" rx="2.5" />
        <path d="M12.5 3.5v13M6 7.5 8.5 10 6 12.5" />
      </svg>
    </button>
  );
}
